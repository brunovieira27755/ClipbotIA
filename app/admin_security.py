"""Server-side authorization for the Rabbit owner console."""
import os
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException

OWNER_EMAIL = "conta@rabbitdesign.com.br"


def is_owner(user: dict) -> bool:
    """Only the one configured, verified Supabase account can see admin data."""
    configured = os.environ.get("RABBIT_ADMIN_OWNER_USER_ID", "")
    try:
        owner = UUID(configured)
        confirmed = datetime.fromisoformat(user["email_confirmed_at"].replace("Z", "+00:00"))
        identities = user.get("identities")
        allowed = (
            owner.int != 0
            and str(owner) == configured
            and user.get("id") == configured
            and user.get("email") == OWNER_EMAIL
            and user.get("role") == "authenticated"
            and user.get("is_anonymous") is False
            and confirmed.tzinfo is not None
            and confirmed <= datetime.now(timezone.utc)
            and isinstance(identities, list)
            and any(
                isinstance(identity, dict)
                and identity.get("provider") == "google"
                and identity.get("user_id") == configured
                for identity in identities
            )
        )
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
        allowed = False
    return allowed


def require_owner(user: dict) -> None:
    if not is_owner(user):
        raise HTTPException(403, "Acesso administrativo negado")
