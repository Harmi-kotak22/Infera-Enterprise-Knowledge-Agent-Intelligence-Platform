import argparse
import sys
import uuid
from pathlib import Path

import httpx
from sqlalchemy.dialects.postgresql import insert

# Running this file directly puts scripts/ rather than the backend root on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.modules.identity.models import PlatformAdmin
from app.modules.identity.repositories import ensure_profile
from db.session import SessionLocal


def display_name_for_auth_user(auth_user: dict[str, object], email: str) -> str:
    metadata = auth_user.get("user_metadata")
    if isinstance(metadata, dict):
        display_name = metadata.get("display_name") or metadata.get("full_name")
        if isinstance(display_name, str) and display_name.strip():
            return display_name.strip()[:255]
    return email.split("@", 1)[0][:255] or "Platform administrator"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Provision an existing verified Supabase user as a platform admin."
    )
    parser.add_argument("user_id", type=uuid.UUID)
    args = parser.parse_args()

    settings = get_settings()
    service_key = (
        settings.SUPABASE_SERVICE_ROLE_KEY.get_secret_value()
        if settings.SUPABASE_SERVICE_ROLE_KEY
        else ""
    )
    if not settings.SUPABASE_URL or not service_key:
        parser.error(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured "
            "in the backend environment"
        )

    auth_user_url = (
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{args.user_id}"
    )
    try:
        response = httpx.get(
            auth_user_url,
            headers={
                "apikey": service_key,
                "Authorization": f"Bearer {service_key}",
            },
            timeout=10.0,
        )
    except httpx.RequestError:
        parser.error("Could not reach the Supabase Auth admin API")
    if not response.is_success:
        parser.error("Supabase Auth could not verify the specified user")
    try:
        result = response.json()
    except ValueError:
        parser.error("Supabase Auth returned an invalid user response")

    auth_user = result.get("user", result) if isinstance(result, dict) else None
    if (
        not isinstance(auth_user, dict)
        or str(auth_user.get("id")) != str(args.user_id)
        or not auth_user.get("email")
        or not auth_user.get("email_confirmed_at")
        and not auth_user.get("confirmed_at")
    ):
        parser.error("The specified user must exist and have a verified email")

    email = str(auth_user["email"]).strip().casefold()
    with SessionLocal() as db:
        ensure_profile(
            db,
            args.user_id,
            display_name_for_auth_user(auth_user, email),
            email,
        )
        statement = (
            insert(PlatformAdmin)
            .values(profile_id=args.user_id, is_active=True)
            .on_conflict_do_update(
                index_elements=[PlatformAdmin.profile_id],
                set_={"is_active": True},
            )
        )
        db.execute(statement)
        db.commit()

    print(f"Platform administrator provisioned: {args.user_id}")


if __name__ == "__main__":
    main()
