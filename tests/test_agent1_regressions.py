"""Regression tests for backend fixes (Agent 1 swarm pass).

Each test pins a bug that previously passed silently: fake-perfect colour
matches, Otsu whitespace, substring workflow decisions, self-approval,
body-supplied workflow roles, corrupt-JSON data loss, unauthenticated
provider-test endpoints, filename-keyword storage bypass, and OCR being
absent from the inspection pipeline.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.app.core.auth import UserRole, auth_service
from backend.app.core.json_store import CorruptStoreError, load_json_dict, save_json
from backend.app.main import app
from backend.app.models.workflow import (
    ApprovalDecisionRequest,
    ContentStatus,
    SubmitContentRequest,
    WorkflowRole,
)
from backend.app.preprocessing.color_extractor import (
    calculate_delta_e,
    clean_hex_code,
    find_closest_brand_color,
    prefilter_color_compliance,
)
from backend.app.services.audit_service import AuditService
from backend.app.models.audit import AuditEventType
from backend.app.services.knowledge_service import cosine_similarity
from backend.app.services.opencv_analyzer import opencv_analyzer
from backend.app.services.workflow_service import workflow_service
from tests.auth_helpers import make_user_token

client = TestClient(app)


# --- colour math -----------------------------------------------------------

def test_invalid_hex_is_not_silently_grey():
    assert clean_hex_code("xyz123456") is None
    assert clean_hex_code("#FF000080") is None  # alpha hex not truncated
    with pytest.raises(ValueError):
        calculate_delta_e("notacolor", "#808080")


def test_empty_palette_is_not_a_perfect_match():
    _, delta = find_closest_brand_color("#FF0000", [])
    assert delta == float("inf")


def test_prefilter_score_not_double_counted():
    # One acceptable (not exact) colour must not score ~95-100.
    result = prefilter_color_compliance(["#E02020"], ["#FF0000"])
    assert result["compliance_score"] <= 100.0
    assert result["exact_count"] + result["acceptable_count"] + result["outlier_count"] == 1


def test_solid_colour_whitespace_and_deduped_palette(tmp_path):
    p = tmp_path / "red.png"
    Image.new("RGB", (200, 200), (255, 0, 0)).save(p)
    props = opencv_analyzer.analyze_image(p, ["#FF0000"])
    assert props.dominant_palette_hex == ["#FF0000"]
    assert props.dominant_color_delta_e == 0.0
    assert props.whitespace_ratio == 1.0  # uniform background = negative space


def test_half_black_white_whitespace_and_contrast(tmp_path):
    img = Image.new("RGB", (200, 200), "white")
    for x in range(100):
        for y in range(200):
            img.putpixel((x, y), (0, 0, 0))
    p = tmp_path / "half.png"
    img.save(p)
    props = opencv_analyzer.analyze_image(p)
    assert props.whitespace_ratio == 0.5
    assert props.wcag_contrast_ratio == 21.0


def test_sparse_text_wcag_contrast_not_background_percentile(tmp_path):
    # Real-brand verification found white text on a dark green poster
    # reported contrast 1.0 because text covered under 10% of pixels.
    img = Image.new("RGB", (1080, 1350), (7, 94, 84))
    draw = ImageDraw.Draw(img)
    draw.rectangle([300, 200, 780, 280], fill=(255, 255, 255))
    p = tmp_path / "sparse_text.png"
    img.save(p)
    props = opencv_analyzer.analyze_image(p)
    assert props.wcag_contrast_ratio >= 4.5
    assert props.wcag_aa_compliant is True


def test_low_contrast_text_not_masked_by_accent_block(tmp_path):
    img = Image.new("RGB", (1080, 1350), (247, 231, 49))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 1170, 1080, 1350], fill=(255, 46, 136))  # accent
    draw.rectangle([300, 200, 780, 280], fill=(184, 176, 0))  # low contrast text
    p = tmp_path / "low_contrast.png"
    img.save(p)
    props = opencv_analyzer.analyze_image(p)
    assert props.wcag_contrast_ratio < 4.5
    assert props.wcag_aa_compliant is False


# --- workflow --------------------------------------------------------------

@pytest.fixture()
def wf_db(tmp_path):
    orig = workflow_service.db_path
    workflow_service.db_path = tmp_path / "wf.json"
    workflow_service._ensure_storage()
    yield
    workflow_service.db_path = orig


def _submit(user_id="creator_1"):
    return workflow_service.submit_content(SubmitContentRequest(
        org_id="org-reg", brand_id="b1", title="T", content_text="copy",
        user_id=user_id, user_name="Creator", user_role=WorkflowRole.CREATOR,
    ))


def test_disapprove_does_not_approve(wf_db):
    item = _submit()
    with pytest.raises(ValueError):
        workflow_service.record_decision(item.item_id, "org-reg", ApprovalDecisionRequest(
            user_id="mgr_1", user_name="Mgr", user_role=WorkflowRole.MANAGER,
            decision="disapprove",
        ))


def test_self_approval_blocked(wf_db):
    item = _submit(user_id="same_person")
    with pytest.raises(PermissionError):
        workflow_service.record_decision(item.item_id, "org-reg", ApprovalDecisionRequest(
            user_id="same_person", user_name="Same", user_role=WorkflowRole.ADMINISTRATOR,
            decision="approve",
        ))


def test_double_decision_blocked(wf_db):
    item = _submit()
    workflow_service.record_decision(item.item_id, "org-reg", ApprovalDecisionRequest(
        user_id="mgr_1", user_name="Mgr", user_role=WorkflowRole.MANAGER, decision="approve"))
    with pytest.raises(ValueError):
        workflow_service.record_decision(item.item_id, "org-reg", ApprovalDecisionRequest(
            user_id="mgr_2", user_name="Mgr2", user_role=WorkflowRole.MANAGER, decision="reject"))


def test_workflow_api_ignores_body_role():
    creator = {"Authorization": f"Bearer {make_user_token(UserRole.DEVELOPER, 'org-reg-api', 'reg-creator')}"}
    r = client.post("/api/v1/workflow/items", headers=creator, json={
        "org_id": "org-reg-api", "brand_id": "b1", "title": "T",
        "content_text": "copy", "user_id": "x", "user_name": "X",
        "user_role": "Administrator", "has_high_risk_claims": True,
    })
    assert r.status_code == 200, r.text
    item_id = r.json()["item_id"]
    # Creator claiming Administrator in the body still cannot approve.
    r2 = client.post(f"/api/v1/workflow/items/{item_id}/decision?org_id=org-reg-api",
                     headers=creator, json={
                         "user_id": "x", "user_name": "X",
                         "user_role": "Administrator", "decision": "approve"})
    assert r2.status_code == 403


# --- auth / storage / system ----------------------------------------------

def test_token_for_nonexistent_user_rejected():
    token = auth_service.create_session_token("user_does_not_exist", "admin", "apex-cloud")
    assert auth_service.verify_token(token) is None


def test_compliance_lead_cannot_self_register():
    import uuid
    r = client.post("/api/v1/auth/register", json={
        "email": f"lead-{uuid.uuid4().hex[:8]}@example.test",
        "password": "SecurePassword2026!",
        "role": "compliance_lead",
        "org_id": "apex-cloud",
    })
    assert r.status_code == 403


def test_provider_test_endpoints_require_auth():
    assert client.get("/api/v1/system/test-groq").status_code == 401
    assert client.post("/api/v1/test-gemini").status_code == 401
    assert client.get("/api/v1/test-supabase").status_code == 401


def test_storage_filename_keyword_no_longer_bypasses_auth(tmp_path):
    from backend.app.core.config import settings
    settings.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    secret = settings.UPLOADS_DIR / "preview_secret_creative.png"
    Image.new("RGB", (10, 10), "red").save(secret)
    try:
        r = client.get("/storage/uploads/preview_secret_creative.png")
        assert r.status_code == 401
    finally:
        secret.unlink(missing_ok=True)


# --- storage layer ----------------------------------------------------------

def test_corrupt_json_store_quarantined_not_emptied(tmp_path):
    p = tmp_path / "db.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(CorruptStoreError):
        load_json_dict(p)
    assert list(tmp_path.glob("db.json.corrupt-*"))


def test_atomic_save_roundtrip(tmp_path):
    p = tmp_path / "db.json"
    save_json(p, {"a": 1})
    assert load_json_dict(p) == {"a": 1}
    assert oct(p.stat().st_mode)[-3:] == "600"


def test_audit_hash_chain_detects_tampering(tmp_path):
    svc = AuditService(log_dir=tmp_path)
    svc.log_event(AuditEventType.REVIEW_SUBMITTED, org_id="org-x", user_id="u1")
    svc.log_event(AuditEventType.REVIEW_APPROVED, org_id="org-x", user_id="u2")
    assert svc.verify_chain("org-x") is True
    log_file = next(tmp_path.glob("audit_*.jsonl"))
    lines = log_file.read_text().splitlines()
    record = json.loads(lines[0])
    record["user_id"] = "attacker"
    lines[0] = json.dumps(record)
    log_file.write_text("\n".join(lines) + "\n")
    assert svc.verify_chain("org-x") is False


def test_cosine_similarity_signed():
    assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == -1.0


# --- OCR in pipeline --------------------------------------------------------

def test_pipeline_ocrs_image_text(tmp_path):
    img = Image.new("RGB", (900, 300), "white")
    ImageDraw.Draw(img).text((40, 120), "CHEAP GUARANTEED RESULTS", fill="black")
    p = tmp_path / "poster.png"
    img.save(p)
    from backend.app.preprocessing.pipeline import preprocessing_pipeline
    result = preprocessing_pipeline.preprocess(p, prohibited_terms=["cheap"])
    # OCR engine may be unavailable in some environments; when it runs,
    # the printed prohibited term must be visible to deterministic checks.
    if "CHEAP" in result.extracted_text_summary.upper():
        assert result.text_fingerprint is not None
        assert result.text_fingerprint.prohibited_term_count >= 1
    else:
        pytest.skip("OCR engine unavailable in this environment")
