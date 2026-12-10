"""Seed per-cafe staff login accounts for JWT authentication."""
import argparse
from sqlalchemy import select
from app.core.security import hash_password
from app.database.connection import SessionLocal
from app.database.models import Cafe, StaffUser


def seed_all_cafes(password: str = "staff123") -> None:
    """Create a default staff_<cafe_id> account for every cafe in the database."""
    with SessionLocal() as db:
        for cafe in db.scalars(select(Cafe).order_by(Cafe.cafe_id)).all():
            username = f"staff_{cafe.cafe_id.lower()}"
            user = db.scalar(select(StaffUser).where(StaffUser.username == username))
            if user is None:
                db.add(StaffUser(cafe_id=cafe.cafe_id, username=username, password_hash=hash_password(password)))
                print(f"Created staff user: {username} (cafe={cafe.cafe_id})")
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed staff accounts for cafes.")
    parser.add_argument("--password", default="staff123", help="Initial password for seeded accounts.")
    args = parser.parse_args()
    seed_all_cafes(password=args.password)
