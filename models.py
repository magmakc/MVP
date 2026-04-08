"""Pydantic-модели для API запросов и ответов."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


# ==========================================
# Аутентификация
# ==========================================

class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=100)
    password: str = Field(..., min_length=4, max_length=200)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    created_at: str


# ==========================================
# Профиль
# ==========================================

class ProfileResponse(BaseModel):
    user: UserResponse
    sessions: list[SessionSummary]


class SessionSummary(BaseModel):
    id: str
    created_at: str
    genre: str
    player_name: str


class CharacterInfo(BaseModel):
    stats: dict[str, int]
    inventory: list[str]


# ==========================================
# Сохранения
# ==========================================

class SaveCreateResponse(BaseModel):
    save_id: int
    session_id: str
    is_autosave: bool


class SaveInfo(BaseModel):
    id: int
    session_id: str
    created_at: str
    is_autosave: bool


class SaveListResponse(BaseModel):
    saves: list[SaveInfo]


class SaveLoadResponse(BaseModel):
    session_id: str
    messages: list[HistoryMessage]


# ==========================================
# Чат (существующие)
# ==========================================

class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1, max_length=32000)
    message_type: Literal["say", "do", "story"] = "say"


class ChatResponse(BaseModel):
    response: str
    session_id: str


class ResetRequest(BaseModel):
    session_id: str = Field(..., min_length=1)


class ResetResponse(BaseModel):
    greeting: str
    session_id: str


GenreCode = Literal["fantasy", "sci-fi", "horror", "detective"]


class SettingsRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    genre: GenreCode
    player_name: str = Field(..., min_length=1, max_length=200)


class SettingsResponse(BaseModel):
    greeting: str
    session_id: str
    genre: str
    player_name: str


class HistoryMessage(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    timestamp: str
    message_type: Literal["say", "do", "story"] = "say"


class HistoryResponse(BaseModel):
    messages: list[HistoryMessage]
    genre: str
    player_name: str
