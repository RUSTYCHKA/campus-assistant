from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import decode_token
from app.models import RevokedToken, Role, User

bearer_scheme = HTTPBearer(auto_error=False)
AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}


async def get_token_payload(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется авторизация", headers=AUTH_HEADERS)
    try:
        payload = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Недействительный или просроченный токен", headers=AUTH_HEADERS
        ) from exc
    if payload.get("type") != "access" or not payload.get("sub") or not payload.get("jti"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Недействительный токен", headers=AUTH_HEADERS)
    return payload


async def get_current_user(
    payload: dict = Depends(get_token_payload),
    db: AsyncSession = Depends(get_db),
) -> User:
    if await db.get(RevokedToken, str(payload["jti"])) is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Сессия завершена", headers=AUTH_HEADERS)
    try:
        user_id = UUID(str(payload["sub"]))
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Недействительный токен", headers=AUTH_HEADERS) from exc
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Пользователь не найден или заблокирован", headers=AUTH_HEADERS
        )
    return user


def require_roles(*roles: Role):
    async def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав")
        return user

    return dependency
