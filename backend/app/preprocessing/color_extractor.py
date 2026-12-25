from collections import Counter
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
from colorthief import ColorThief
from PIL import Image
from pydantic import BaseModel, Field

class ExtractedColor(BaseModel):
    hex_code: str = Field(description="Hex color code, e.g. #0055FF")
    rgb: Tuple[int, int, int] = Field(description="RGB tuple (0-255)")
    lab: Tuple[float, float, float] = Field(description="CIELAB (L*, a*, b*) coordinates")
    percentage: float = Field(default=0.0, description="Approximate coverage percentage")

class DetailedExtractedColor(BaseModel):
    hex_code: str = Field(description="Hex color code, e.g. #0055FF")
    rgb: Tuple[int, int, int] = Field(description="RGB tuple (0-255)")
    hsl: Tuple[int, int, int] = Field(description="HSL tuple (H: 0-360, S: 0-100, L: 0-100)")
    percentage: float = Field(default=0.0, description="Pixel coverage percentage in design")
    role: str = Field(default="Secondary", description="Color role: Dominant, Primary Accent, Secondary, Background")
    is_dark: bool = Field(default=False, description="True if text should be light on this color")
    contrast_white: float = Field(default=1.0, description="WCAG contrast ratio against white")
    contrast_black: float = Field(default=1.0, description="WCAG contrast ratio against black")
    color_family: str = Field(default="Neutral", description="Human-readable color family")

class ColorPaletteResult(BaseModel):
    dominant_color: ExtractedColor
    palette: List[ExtractedColor] = Field(default_factory=list)
    hex_list: List[str] = Field(default_factory=list)

class DetailedPaletteResult(BaseModel):
    dominant_color: DetailedExtractedColor
    palette: List[DetailedExtractedColor] = Field(default_factory=list)
    hex_list: List[str] = Field(default_factory=list)
    harmony_type: str = Field(default="Dynamic", description="Detected color harmony")
    color_distribution: List[Dict[str, Any]] = Field(default_factory=list)

def clean_hex_code(hex_code: str) -> Optional[str]:
    """Strictly parse #RGB / #RRGGBB (optional leading #). Anything else -> None.

    Previously non-hex characters were stripped, so "xyz123456" or an
    8-digit alpha hex silently became a different colour.
    """
    if not hex_code or not isinstance(hex_code, str):
        return None
    raw = hex_code.strip()
    if raw.startswith("#"):
        raw = raw[1:]
    if not re.fullmatch(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}", raw):
        return None
    if len(raw) == 3:
        raw = "".join(c * 2 for c in raw)
    return f"#{raw.upper()}"

def rgb_to_hex(r: int, g: int, b: int) -> str:
    r_clamped = max(0, min(255, int(r)))
    g_clamped = max(0, min(255, int(g)))
    b_clamped = max(0, min(255, int(b)))
    return f"#{r_clamped:02X}{g_clamped:02X}{b_clamped:02X}"

def hex_to_rgb(hex_code: str) -> Tuple[int, int, int]:
    cleaned = clean_hex_code(hex_code)
    if not cleaned:
        raise ValueError(f"Invalid hex colour: {hex_code!r}")
    s = cleaned.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)

def rgb_to_xyz(r: int, g: int, b: int) -> Tuple[float, float, float]:
    r_lin = r / 255.0
    g_lin = g / 255.0
    b_lin = b / 255.0

    r_lin = ((r_lin + 0.055) / 1.055) ** 2.4 if r_lin > 0.04045 else r_lin / 12.92
    g_lin = ((g_lin + 0.055) / 1.055) ** 2.4 if g_lin > 0.04045 else g_lin / 12.92
    b_lin = ((b_lin + 0.055) / 1.055) ** 2.4 if b_lin > 0.04045 else b_lin / 12.92

    r_lin *= 100.0
    g_lin *= 100.0
    b_lin *= 100.0

    x = r_lin * 0.4124 + g_lin * 0.3576 + b_lin * 0.1805
    y = r_lin * 0.2126 + g_lin * 0.7152 + b_lin * 0.0722
    z = r_lin * 0.0193 + g_lin * 0.1192 + b_lin * 0.9505
    return x, y, z

def xyz_to_lab(x: float, y: float, z: float) -> Tuple[float, float, float]:
    xn, yn, zn = 95.047, 100.000, 108.883
    xr = x / xn
    yr = y / yn
    zr = z / zn

    def f(t: float) -> float:
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t) + (16.0 / 116.0)

    fx, fy, fz = f(xr), f(yr), f(zr)
    l_star = (116.0 * fy) - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)
    return round(l_star, 2), round(a_star, 2), round(b_star, 2)

def rgb_to_lab(r: Any, g: Optional[int] = None, b: Optional[int] = None) -> Tuple[float, float, float]:
    if isinstance(r, (tuple, list)) and len(r) >= 3:
        r_val, g_val, b_val = int(r[0]), int(r[1]), int(r[2])
    else:
        r_val, g_val, b_val = int(r), int(g or 0), int(b or 0)
    x, y, z = rgb_to_xyz(r_val, g_val, b_val)
    return xyz_to_lab(x, y, z)

def rgb_to_hsl(r: int, g: int, b: int) -> Tuple[int, int, int]:
    rn, gn, bn = r / 255.0, g / 255.0, b / 255.0
    cmax, cmin = max(rn, gn, bn), min(rn, gn, bn)
    delta = cmax - cmin
    l = (cmax + cmin) / 2.0

    if delta == 0:
        h, s = 0.0, 0.0
    else:
        s = delta / (1.0 - abs(2.0 * l - 1.0))
        if cmax == rn:
            h = 60.0 * (((gn - bn) / delta) % 6)
        elif cmax == gn:
            h = 60.0 * (((bn - rn) / delta) + 2)
        else:
            h = 60.0 * (((rn - gn) / delta) + 4)

    return int(round(h)), int(round(s * 100)), int(round(l * 100))

def calculate_wcag_contrast(r: int, g: int, b: int) -> Tuple[float, float, bool]:
    def channel_l(c: float) -> float:
        c_norm = c / 255.0
        return ((c_norm + 0.055) / 1.055) ** 2.4 if c_norm > 0.03928 else c_norm / 12.92

    lum = 0.2126 * channel_l(r) + 0.7152 * channel_l(g) + 0.0722 * channel_l(b)
    lum_white = 1.0
    lum_black = 0.0

    c_white = round((lum_white + 0.05) / (lum + 0.05), 1)
    c_black = round((lum + 0.05) / (lum_black + 0.05), 1)
    is_dark = lum < 0.35
    return c_white, c_black, is_dark

def get_color_family(h: int, s: int, l: int) -> str:
    if l < 15:
        return "Obsidian Black / Deep Dark"
    if l > 88 and s < 15:
        return "Pure White / Neutral Light"
    if s < 12:
        return "Neutral Gray"
    if h < 15 or h >= 345:
        return "Crimson / Red"
    if h < 45:
        return "Orange / Amber"
    if h < 70:
        return "Yellow / Gold"
    if h < 150:
        return "Green / Emerald"
    if h < 200:
        return "Cyan / Teal"
    if h < 260:
        return "Azure / Blue"
    if h < 310:
        return "Violet / Purple"
    return "Magenta / Rose"

def delta_e_from_lab(lab1: Tuple[float, float, float], lab2: Tuple[float, float, float]) -> float:
    delta_l = lab1[0] - lab2[0]
    delta_a = lab1[1] - lab2[1]
    delta_b = lab1[2] - lab2[2]
    return round(math.sqrt(delta_l**2 + delta_a**2 + delta_b**2), 2)

def calculate_delta_e(hex1: str, hex2: str) -> float:
    rgb1 = hex_to_rgb(hex1)
    rgb2 = hex_to_rgb(hex2)
    lab1 = rgb_to_lab(*rgb1)
    lab2 = rgb_to_lab(*rgb2)
    return delta_e_from_lab(lab1, lab2)

def find_closest_brand_color(detected_hex: str, brand_palette: List[str]) -> Tuple[str, float]:
    valid_palette = [clean_hex_code(c) for c in brand_palette if clean_hex_code(c)]
    if not valid_palette:
        # No approved palette => no match can be claimed (was 0.0 = perfect).
        return detected_hex, float("inf")

    det_clean = clean_hex_code(detected_hex)
    if not det_clean:
        return valid_palette[0], float("inf")
    best_match = valid_palette[0]
    min_delta = calculate_delta_e(det_clean, best_match)

    for brand_color in valid_palette[1:]:
        delta = calculate_delta_e(det_clean, brand_color)
        if delta < min_delta:
            min_delta = delta
            best_match = brand_color

    return best_match, min_delta

def detect_color_harmony(palette: List[DetailedExtractedColor]) -> str:
    if not palette:
        return "Minimalist Neutral"

    hues = [c.hsl[0] for c in palette if c.hsl[1] > 15 and 15 < c.hsl[2] < 88]
    if len(hues) <= 1:
        return "Monochromatic / High-Contrast Minimalist"

    hue_diffs = [abs(hues[i] - hues[j]) for i in range(len(hues)) for j in range(i + 1, len(hues))]
    max_diff = max(hue_diffs) if hue_diffs else 0
    min_diff = min(hue_diffs) if hue_diffs else 0

    if max_diff <= 45:
        return "Analogous Color Harmony"
    if any(150 <= d <= 210 for d in hue_diffs):
        return "Complementary Contrast Harmony"
    if any(110 <= d <= 135 for d in hue_diffs):
        return "Triadic Balanced Harmony"

    return "Dynamic Multi-Accent Harmony"

def extract_detailed_palette(image_path: Path, max_colors: int = 8) -> DetailedPaletteResult:
    try:
        with Image.open(image_path) as img:
            img_rgb = img.convert("RGB")
            img_thumb = img_rgb.resize((150, 150), Image.Resampling.LANCZOS)
            pixels = list(img_thumb.get_flattened_data()) if hasattr(img_thumb, 'get_flattened_data') else list(img_thumb.getdata())
    except Exception as exc:
        # Never fabricate a palette for an unreadable image.
        raise ValueError(f"Could not extract colours from {image_path}: {exc}") from exc

    total_pixels = len(pixels)
    quantized_pixels = [((r // 16) * 16 + 8, (g // 16) * 16 + 8, (b // 16) * 16 + 8) for (r, g, b) in pixels]
    counts = Counter(quantized_pixels)

    clusters: List[Dict[str, Any]] = []
    for rgb, cnt in counts.most_common(50):
        lab = xyz_to_lab(*rgb_to_xyz(*rgb))
        merged = False
        for c in clusters:
            if delta_e_from_lab(lab, c["lab"]) < 12.0:
                total = c["cnt"] + cnt
                c["rgb"] = tuple(round((c["rgb"][i] * c["cnt"] + rgb[i] * cnt) / total) for i in range(3))
                c["lab"] = xyz_to_lab(*rgb_to_xyz(*c["rgb"]))
                c["cnt"] = total
                merged = True
                break
        if not merged:
            clusters.append({"rgb": rgb, "lab": lab, "cnt": cnt})

    clusters.sort(key=lambda x: x["cnt"], reverse=True)
    clusters = clusters[:max_colors]

    palette_items: List[DetailedExtractedColor] = []
    hex_list: List[str] = []
    distribution: List[Dict[str, Any]] = []

    for idx, c in enumerate(clusters):
        rgb = c["rgb"]
        hex_code = rgb_to_hex(*rgb)
        pct = round((c["cnt"] / total_pixels) * 100, 1)
        h, s, l = rgb_to_hsl(*rgb)
        c_white, c_black, is_dark = calculate_wcag_contrast(*rgb)
        family = get_color_family(h, s, l)

        if idx == 0:
            role = "Dominant / Background" if pct > 45 or l > 85 or l < 15 else "Primary Brand Color"
        elif pct > 18:
            role = "Secondary"
        elif s > 40:
            role = "Accent / CTA"
        else:
            role = "Neutral Subtle"

        item = DetailedExtractedColor(
            hex_code=hex_code,
            rgb=rgb,
            hsl=(h, s, l),
            percentage=pct,
            role=role,
            is_dark=is_dark,
            contrast_white=c_white,
            contrast_black=c_black,
            color_family=family
        )
        palette_items.append(item)
        hex_list.append(hex_code)
        distribution.append({
            "hex": hex_code,
            "percentage": pct,
            "role": role,
            "color_family": family
        })

    dom = palette_items[0] if palette_items else DetailedExtractedColor(
        hex_code="#000000", rgb=(0, 0, 0), hsl=(0, 0, 0), percentage=100.0,
        role="Dominant", is_dark=True, contrast_white=21.0, contrast_black=1.0, color_family="Black"
    )
    harmony = detect_color_harmony(palette_items)

    return DetailedPaletteResult(
        dominant_color=dom,
        palette=palette_items,
        hex_list=hex_list,
        harmony_type=harmony,
        color_distribution=distribution
    )

def extract_color_palette(image_path: Path, color_count: int = 6) -> ColorPaletteResult:
    try:
        ct = ColorThief(str(image_path))
        dom_rgb = ct.get_color(quality=5)
        raw_palette = ct.get_palette(color_count=color_count, quality=5)
    except Exception:
        with Image.open(image_path) as img:
            img = img.convert("RGB")
            img = img.resize((50, 50))
            colors = img.getcolors(maxcolors=2500)
            if colors:
                sorted_colors = sorted(colors, key=lambda x: x[0], reverse=True)
                dom_rgb = sorted_colors[0][1]
                raw_palette = [c[1] for c in sorted_colors[:color_count]]
            else:
                dom_rgb = (128, 128, 128)
                raw_palette = [dom_rgb]

    dom_hex = rgb_to_hex(*dom_rgb)
    dom_lab = rgb_to_lab(*dom_rgb)
    dom_color = ExtractedColor(
        hex_code=dom_hex,
        rgb=dom_rgb,
        lab=dom_lab,
        percentage=0.0
    )

    palette_list: List[ExtractedColor] = []
    hex_list: List[str] = []

    for rgb in raw_palette:
        hex_val = rgb_to_hex(*rgb)
        if hex_val not in hex_list:
            hex_list.append(hex_val)
            palette_list.append(ExtractedColor(
                hex_code=hex_val,
                rgb=rgb,
                lab=rgb_to_lab(*rgb),
                percentage=0.0
            ))

    return ColorPaletteResult(
        dominant_color=dom_color,
        palette=palette_list,
        hex_list=hex_list
    )

def prefilter_color_compliance(
    detected_hex_list: List[str],
    approved_palette: List[str]
) -> Dict[str, Any]:
    clean_approved = [clean_hex_code(c) for c in approved_palette if clean_hex_code(c)]
    if not clean_approved:
        return {
            "compliance_score": 100.0,
            "verdict": "NO_PALETTE_RESTRICTIONS",
            "matches": [],
            "outliers": [],
            "summary": "No approved palette configured; all colors allowed."
        }

    results = []
    exact_count = 0
    acceptable_count = 0
    outlier_count = 0

    for det in detected_hex_list:
        clean_det = clean_hex_code(det) or det
        closest, d_e = find_closest_brand_color(clean_det, clean_approved)

        if d_e <= 3.0:
            status = "EXACT_MATCH"
            exact_count += 1
        elif d_e <= 12.0:
            status = "ACCEPTABLE_TONE"
            acceptable_count += 1
        elif d_e <= 20.0:
            status = "BORDERLINE_DEVIATION"
            outlier_count += 1
        else:
            status = "OFF_BRAND_OUTLIER"
            outlier_count += 1

        results.append({
            "detected_hex": clean_det,
            "closest_approved_hex": closest,
            "delta_e": d_e,
            "status": status,
            "is_compliant": d_e <= 12.0
        })

    total = len(results) if results else 1
    weighted_score = (exact_count * 100.0 + acceptable_count * 75.0) / total
    compliance_score = round(min(100.0, max(0.0, weighted_score)), 1)

    if compliance_score >= 80.0:
        verdict = "PASSED"
        summary = f"Detected colours align with the approved palette (score {compliance_score:.0f}/100; {outlier_count} outlier(s))."
    elif compliance_score >= 50.0:
        verdict = "WARNING"
        summary = f"Minor color deviations detected ({outlier_count} tone(s) outside brand standard)."
    else:
        verdict = "FAILED"
        summary = f"Significant off-brand colors detected ({outlier_count} color(s) diverge from approved guidelines)."

    return {
        "compliance_score": compliance_score,
        "verdict": verdict,
        "summary": summary,
        "exact_count": exact_count,
        "acceptable_count": acceptable_count,
        "outlier_count": outlier_count,
        "details": results
    }
