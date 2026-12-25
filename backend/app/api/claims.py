from __future__ import annotations
import logging
from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException

from backend.app.models.claim_verification import (
    ClaimVerificationReport,
    ClaimVerificationRequest,
    HumanClaimReviewDecision,
)
from backend.app.core.auth import UserContext, UserRole, get_current_user, require_authenticated_user, verify_tenant_access
from backend.app.services.claim_verification_service import claim_verification_engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/claims", tags=["Promotional Claim Verification Engine"])


@router.post("/verify", response_model=ClaimVerificationReport)
async def verify_claims_endpoint(request: ClaimVerificationRequest, user: UserContext = Depends(get_current_user)):
    """
    Audits creative copy and media assets against the organization's approved
    Brand Knowledge Base to detect and verify promotional claims.

    Classifies findings into:
    1. Verified against approved evidence
    2. Unsupported
    3. Contradictory
    4. Potentially outdated
    5. Requires human verification

    Enforces:
    - Never assume a claim is true based only on AI model knowledge.
    - High-risk claims must require authorised human review.
    """
    verify_tenant_access(user, request.org_id)
    try:
        return await claim_verification_engine.verify_claims(request)
    except Exception as exc:
        logger.error("Claim verification execution failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Claim verification failed.")


@router.post("/human-review")
def submit_human_review_decision(decision: HumanClaimReviewDecision, user: UserContext = Depends(require_authenticated_user)):
    """
    Records an authorized human compliance review decision for high-risk claims
    (General Counsel, Chief Compliance Officer, Brand Director).
    """
    if user.role not in (UserRole.ADMIN, UserRole.COMPLIANCE_LEAD):
        raise HTTPException(status_code=403, detail="Forbidden: claim sign-off requires Admin or Compliance Lead.")
    decision.reviewer_name = user.full_name or user.email or decision.reviewer_name
    decision.reviewer_role = user.role.value
    try:
        return claim_verification_engine.record_human_decision(decision)
    except Exception as exc:
        logger.error("Failed to record human claim decision: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to record review.")
