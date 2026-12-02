import getpass
import sys
from pathlib import Path

# When executed directly (for example, python scripts/create_owner.py),
# Python does not add the backend directory to sys.path automatically.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import User
from app.security import hash_password


def main() -> None:
    Base.metadata.create_all(bind=engine)
    email = input("Owner email: ").strip().lower()
    password = getpass.getpass("Owner password: ")
    confirmation = getpass.getpass("Confirm password: ")
    if not email or len(password) < 12 or password != confirmation:
        print("A valid email and matching password of at least 12 characters are required.", file=sys.stderr)
        raise SystemExit(1)

    with SessionLocal() as db:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is not None:
            print("Owner account already exists.", file=sys.stderr)
            raise SystemExit(1)
        db.add(User(email=email, password_hash=hash_password(password)))
        db.commit()
    print("Owner account created.")


if __name__ == "__main__":
    main()
