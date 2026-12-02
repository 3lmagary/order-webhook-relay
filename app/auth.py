from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import secrets

import bcrypt
from dotenv import load_dotenv
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Store, User

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

JWT_SECRET = os.getenv("JWT_SECRET")
if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET is missing in .env")

ALGORITHM = "HS256"
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Hash a plain password using bcrypt with a random salt."""
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain password against a stored bcrypt hash."""
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(user_id: int, expires_minutes: int = 30) -> str:
    """Create a signed JWT containing user_id (sub) and expiration (exp)."""
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def decode_access_token(token: str) -> int:
    """Verify a JWT signature/expiration and return the integer user_id."""
    payload = jwt.decode(token, JWT_SECRET, algorithms=[ALGORITHM])
    return int(payload["sub"])


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    حارس التوثيق (Auth Gatekeeper): يتأكد من التوكن ويرجع كائن User الحقيقي.
    """
    if credentials is None:
        raise HTTPException(status_code=401, detail="Missing authentication token")
    try:
        user_id = decode_access_token(credentials.credentials)

    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=401, detail="User Not Found")
    return user


def generate_api_key() -> str:
    """Generate a high-entropy random API key for a store."""
    return f"whk_{secrets.token_urlsafe(32)}"


def hash_api_key(raw_key: str) -> str:
    """Hash an API key deterministically with SHA-256 for fast DB lookup."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def get_store_by_api_key(
    x_api_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Store:
    """
    حارس الـ Webhook: يتحقق من X-API-Key ويرجع المتجر الحقيقي من PostgreSQL.
    """
    if not x_api_key:
        raise HTTPException(status_code=401, detail="Missing API Key.")
    key_hash = hash_api_key(x_api_key)
    store_key = db.scalar(select(Store).where(Store.api_key_hash == key_hash))
    if store_key is None:
        raise HTTPException(status_code=401, detail="Invalid API Key.")
    return store_key