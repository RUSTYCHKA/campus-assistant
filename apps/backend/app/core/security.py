from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

password_hash = PasswordHash.recommended()
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return password_hash.verify(password, hashed)
    except Exception:
        return False


def create_token(subject: str, token_type: str, lifetime: timedelta) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": subject, "type": token_type, "iat": now, "exp": now + lifetime, "jti": str(uuid4())},
        settings.secret_key,
        algorithm=ALGORITHM,
    )


def create_token_pair(subject: str) -> tuple[str, str]:
    access = create_token(subject, "access", timedelta(minutes=settings.access_token_minutes))
    refresh = create_token(subject, "refresh", timedelta(days=settings.refresh_token_days))
    return access, refresh


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
