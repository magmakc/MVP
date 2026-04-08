"""Аутентификация, хеширование паролей и JWT-сессии."""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import HTTPException, Request
from pydantic import BaseModel

# ---------- Настройки ----------
JWT_SECRET = os.environ.get("JWT_SECRET", "change-me-in-production")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.environ.get("JWT_EXPIRE_HOURS", "72"))

BCRYPT_ROUNDS = 12


# ---------- Утилиты хеширования ----------
def hash_password(plain_password: str) -> str:
    """Хеширует пароль с помощью bcrypt."""
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Проверяет соответствие пароля хешу."""
    return bcrypt.checkpw(
        plain_password.encode("utf-8"), hashed_password.encode("utf-8")
    )


# ---------- JWT ----------
def create_jwt_token(user_id: int, username: str, role: str) -> str:
    """Создаёт JWT-токен."""
    expire = datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_jwt_token(token: str) -> dict[str, Any]:
    """Декодирует и валидирует JWT-токен."""
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Токен истёк")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Неверный токен")


def create_access_token_response(user_id: int, username: str, role: str) -> dict:
    """Возвращает стандартный ответ с токеном."""
    token = create_jwt_token(user_id, username, role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": username,
        "role": role,
    }


# ---------- Pydantic модели ----------
class RegisterRequest(BaseModel):
    username: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


# ---------- FastAPI зависимости (Dependency Injection) ----------
async def get_current_user(
    request: Request,
) -> dict[str, Any]:
    """Получает текущего пользователя из cookie."""
    token = request.cookies.get("auth_token")
    if not token:
        raise HTTPException(status_code=401, detail="Не авторизован")
    payload = decode_jwt_token(token)
    return payload


async def get_current_user_optional(
    request: Request,
) -> dict[str, Any] | None:
    """Получает текущего пользователя или None (необязательная авторизация)."""
    token = request.cookies.get("auth_token")
    if not token:
        return None
    try:
        return decode_jwt_token(token)
    except HTTPException:
        return None


async def require_admin(
    request: Request,
) -> dict[str, Any]:
    """Проверяет, что пользователь — админ."""
    token = request.cookies.get("auth_token")
    if not token:
        raise HTTPException(status_code=401, detail="Не авторизован")
    user = decode_jwt_token(token)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Доступ запрещён")
    return user
