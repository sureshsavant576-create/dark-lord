"""Brand DNA is AI-only: no key -> honest error, never a rule-based fake."""
import pytest
from fastapi.testclient import TestClient

from backend.app.ai.base import ProviderStatus
from backend.app.ai.base import ContentAnalysisRequest
from backend.app.ai.gemini_provider import (
    build_creative_analysis_prompt, parse_multimodal_evaluation,
)
from backend.app.core.config import settings
from backend.app.main import app
from backend.app.models.brand_dna import BrandDNAInput
from backend.app.services.brand_dna_service import (
    BrandDNAUnavailableError, brand_dna_service, parse_brand_dna_synthesis,
)

client = TestClient(app, raise_server_exceptions=False)
INPUT = {
    "company_name": "NoKey Co", "industry": "SaaS",
    "business_description": "Tools", "products_and_services": "App",
    "target_audience": "Teams", "company_values": "Honesty",
    "brand_positioning": "Simple tools", "desired_customer_perception": "Trusted",
    "communication_personality": "Direct", "reference_brands": "",
}


@pytest.mark.asyncio
async def test_brand_dna_without_ai_key_raises(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    with pytest.raises(BrandDNAUnavailableError, match="GEMINI_API_KEY"):
        await brand_dna_service.generate_brand_dna(BrandDNAInput(**INPUT))


def test_brand_dna_api_without_ai_key_is_503(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    res = client.post("/api/v1/brands/dna/generate", json=INPUT)
    assert res.status_code == 503
    assert "GEMINI_API_KEY" in res.json()["detail"]


def test_parse_brand_dna_rejects_garbage():
    with pytest.raises(BrandDNAUnavailableError):
        parse_brand_dna_synthesis("not json at all")


def test_creative_prompt_has_hard_violation_scoring_caps():
    prompt = build_creative_analysis_prompt(
        ContentAnalysisRequest(file_path="poster.png", mime_type="image/png",
                               extracted_text="copy", extracted_colors=["#005696"]),
        {"brand_name": "Nandini", "palette": ["#005696"], "logo_url": "oval cow emblem"},
    )
    assert "cap score at 45" in prompt  # prohibited/guarantee claim
    assert "cap score at 55" in prompt  # distorted/recoloured logo
    assert "small print" in prompt
    assert "must NOT push a genuine creative below 70" in prompt


def test_parse_vision_garbage_is_error_not_fake_operational():
    ev = parse_multimodal_evaluation("garbage", "gemini-3.1-flash-lite")
    assert ev.status == ProviderStatus.ERROR
    assert ev.is_ai_generated is False
    assert ev.alignment_score is None
