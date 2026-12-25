import shutil
import tempfile
from pathlib import Path
import pytest

from backend.app.core.config import settings
from backend.app.services.brand_service import brand_service
from backend.app.services.inspection_service import inspection_service
import backend.app.core.auth as auth_mod
from backend.app.core.rate_limiter import rate_limiter

@pytest.fixture(autouse=True, scope="session")
def isolate_test_environment():
    temp_dir = tempfile.mkdtemp(prefix="brandshield_test_")
    temp_path = Path(temp_dir)
    test_db = temp_path / "db"
    test_db.mkdir(parents=True, exist_ok=True)
    test_storage = temp_path / "storage"
    test_guidelines = test_storage / "guidelines"
    test_uploads = test_storage / "uploads"
    test_guidelines.mkdir(parents=True, exist_ok=True)
    test_uploads.mkdir(parents=True, exist_ok=True)

    orig_brand_db = brand_service.db_path
    orig_insp_db = inspection_service.db_path
    orig_users_path = auth_mod.USERS_DB_PATH
    orig_revoked_path = auth_mod.REVOKED_SESSIONS_PATH
    orig_storage_dir = settings.STORAGE_DIR
    orig_uploads_dir = settings.UPLOADS_DIR
    orig_guidelines_dir = settings.GUIDELINES_DIR

    brand_service.db_path = test_db / "brand_profiles.json"
    brand_service._ensure_db()
    inspection_service.db_path = test_db / "inspection_reports.json"
    inspection_service._ensure_db()
    auth_mod.USERS_DB_PATH = test_db / "users.json"
    auth_mod.REVOKED_SESSIONS_PATH = test_db / "revoked_sessions.json"
    auth_mod.auth_service._ensure_dbs()

    settings.STORAGE_DIR = test_storage
    settings.UPLOADS_DIR = test_uploads
    settings.GUIDELINES_DIR = test_guidelines

    yield

    shutil.rmtree(temp_dir, ignore_errors=True)

    brand_service.db_path = orig_brand_db
    inspection_service.db_path = orig_insp_db
    auth_mod.USERS_DB_PATH = orig_users_path
    auth_mod.REVOKED_SESSIONS_PATH = orig_revoked_path
    settings.STORAGE_DIR = orig_storage_dir
    settings.UPLOADS_DIR = orig_uploads_dir
    settings.GUIDELINES_DIR = orig_guidelines_dir


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    with rate_limiter._lock:
        rate_limiter._requests.clear()
    yield


_MOCK_DNA_JSON = """{
  "brand_personality": ["Direct", "Reliable", "Empowering"],
  "brand_positioning": "The trusted standard in its category.",
  "brand_voice_and_tone": {"primary_voice": "Direct and authoritative",
    "contextual_tone": "Formal in docs, direct in marketing", "attributes": ["Clear", "Precise"]},
  "primary_and_secondary_colours": {"primary": "Deep Navy", "secondary": "Slate", "accent": "Emerald"},
  "colour_hex_codes": ["#0F172A", "#2563EB", "#10B981", "#F8FAFC"],
  "typography_recommendations": {"headline_font": "Plus Jakarta Sans", "body_font": "Inter",
    "accent_font": "JetBrains Mono", "hierarchy_notes": "Clear hierarchy"},
  "visual_identity": {"style_ethos": "Minimalist Precision", "iconography": "Mono stroke",
    "negative_space_ratio": "40% - 50%"},
  "photography_preferences": ["Natural light", "Real workflows", "No staged stock"],
  "design_language": {"corner_radius": "8px", "border_treatment": "1px subtle", "elevation": "Soft shadows"},
  "messaging_guidelines": ["Lead with outcomes", "Keep claims verifiable", "Reflect company values"],
  "preferred_terminology": ["Verified", "Enterprise-grade", "Reliable", "Direct", "Standard"],
  "words_to_avoid": ["Magic", "Guaranteed", "Cheap", "Hack", "Untested"],
  "visual_dos_and_donts": {"dos": ["Use approved palette", "Keep whitespace", "Use headline font"],
    "donts": ["Stretch logo", "Use neon colours", "Low-contrast copy"]},
  "confidence_score": 0.92,
  "synthesis_rationale": "Mocked Gemini response for offline tests."
}"""


@pytest.fixture(autouse=True)
def mock_gemini_for_brand_dna(monkeypatch):
    """Brand DNA is AI-only; offline tests mock the Gemini call (no real key).

    Sets a test-only key so settings.has_gemini is true and stubs the
    provider transport. Tests for the no-key path override the key to None.
    """
    from backend.app.ai.gemini_provider import GeminiProvider

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-key")
    monkeypatch.setattr(
        GeminiProvider, "_generate_with_fallback",
        lambda self, contents: (_MOCK_DNA_JSON, "gemini-3.1-flash-lite"),
    )
    yield
