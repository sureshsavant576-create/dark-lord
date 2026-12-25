"""Helpers for tests that need a real authenticated user.

Tokens must belong to a user record that actually exists: verify_token
rejects correctly-signed tokens for non-existent users.
"""
import uuid

from backend.app.core.auth import UserRole, auth_service


def make_user_token(role: UserRole, org_id: str = "default-org", email_prefix: str = "test-user") -> str:
    email = f"{email_prefix}-{uuid.uuid4().hex[:8]}@example.test"
    record = auth_service.register_user(
        email=email,
        password="TestPassword2026!",
        role=role,
        org_id=org_id,
    )
    return auth_service.create_session_token(record.user_id, record.role.value, record.org_id)
