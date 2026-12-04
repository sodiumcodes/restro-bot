"""Seed per-cafe staff login accounts for JWT authentication."""
import argparse
import secrets
from sqlalchemy import select
from app.core.security import hash_password
from app.database.connection import SessionLocal
from app.database.models import Cafe, StaffUser


def seed_all_cafes(password: str | None = None) -> None:
    """Create a staff_<cafe_id> account for every cafe, generating a random password if omitted."""
    with SessionLocal() as db:
        for cafe in db.scalars(select(Cafe).order_by(Cafe.cafe_id)).all():
            username = f"staff_{cafe.cafe_id.lower()}"
            user = db.scalar(select(StaffUser).where(StaffUser.username == username))
            if user is None:
                acct_password = password if password is not None else secrets.token_urlsafe(16)
                db.add(StaffUser(cafe_id=cafe.cafe_id, username=username, password_hash=hash_password(acct_password)))
                if password is None:
                    # Print generated one-time password so operators can record it.
                    print(f"Created staff user: {username} (cafe={cafe.cafe_id}) password={acct_password}")
                else:
                    print(f"Created staff user: {username} (cafe={cafe.cafe_id})")
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed staff accounts for cafes.")
    parser.add_argument("--password", default=None, help="Initial password (random per account if omitted).")
    args = parser.parse_args()
    seed_all_cafes(password=args.password)
