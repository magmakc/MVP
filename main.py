"""Точка входа FastAPI: страница чата и REST API."""

from __future__ import annotations

import aiosqlite
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse

import database as db
import saves
from auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    hash_password,
    verify_password,
    create_jwt_token,
    get_current_user,
    get_current_user_optional,
    require_admin,
)
from llm_client import (
    LLMError,
    build_system_prompt,
    complete_chat,
    complete_opening,
    configure_llm,
    db_rows_to_openrouter_messages,
)
from models import (
    ChatRequest,
    ChatResponse,
    HistoryMessage,
    HistoryResponse,
    ResetRequest,
    ResetResponse,
    SaveCreateResponse,
    SaveInfo,
    SaveListResponse,
    SaveLoadResponse,
    SessionSummary,
    SettingsRequest,
    SettingsResponse,
    ProfileResponse,
    UserResponse,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
logger = logging.getLogger("storyforge")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_db()
    configure_llm()
    # Запуск фоновой задачи автосохранения
    task = asyncio.create_task(saves.autosave_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="StoryForge MVP", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        request,
        "setup.html",
        context={"version": "0.1.0"},
    )


@app.get("/game", response_class=HTMLResponse)
async def game(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        context={"version": "0.1.0"},
    )


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(
        request,
        "login.html",
        context={"version": "0.1.0"},
    )


@app.get("/profile", response_class=HTMLResponse)
async def profile_page(request: Request):
    return templates.TemplateResponse(
        request,
        "profile.html",
        context={"version": "0.1.0"},
    )


# ==========================================
# Аутентификация
# ==========================================

@app.post("/api/auth/register", response_model=TokenResponse)
async def register(body: RegisterRequest):
    existing = await db.get_user_by_username(body.username)
    if existing:
        raise HTTPException(status_code=400, detail="Имя пользователя занято")

    hashed = hash_password(body.password)
    user_id = await db.create_user(body.username, hashed, role="user")
    token = create_jwt_token(user_id, body.username, "user")

    resp = JSONResponse(content={
        "access_token": token,
        "token_type": "bearer",
        "username": body.username,
        "role": "user",
    })
    resp.set_cookie(
        key="auth_token",
        value=token,
        httponly=True,
        max_age=60 * 60 * 72,  # 72 часа
        samesite="lax",
    )
    return resp


@app.post("/api/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest):
    user = await db.get_user_by_username(body.username)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Неверное имя или пароль")

    token = create_jwt_token(user["id"], user["username"], user["role"])
    resp = JSONResponse(content={
        "access_token": token,
        "token_type": "bearer",
        "username": user["username"],
        "role": user["role"],
    })
    resp.set_cookie(
        key="auth_token",
        value=token,
        httponly=True,
        max_age=60 * 60 * 72,
        samesite="lax",
    )
    return resp


@app.post("/api/auth/logout")
async def logout():
    resp = JSONResponse(content={"ok": True})
    resp.delete_cookie(key="auth_token")
    return resp


@app.get("/api/auth/me")
async def get_me(user: dict | None = Depends(get_current_user_optional)):
    if not user:
        return {"authenticated": False}
    return {
        "authenticated": True,
        "user": UserResponse(
            id=int(user["sub"]),
            username=user["username"],
            role=user["role"],
            created_at="",
        ),
    }


# ==========================================
# Админка
# ==========================================

@app.get("/api/admin/users")
async def admin_list_users(admin: dict = Depends(get_current_user)):
    """Список всех пользователей (только для админа)."""
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Доступ запрещён")
    users = await db.list_users()
    return [
        {
            "id": u["id"],
            "username": u["username"],
            "role": u["role"],
            "created_at": u["created_at"],
        }
        for u in users
    ]


@app.delete("/api/admin/users/{user_id}")
async def admin_delete_user(user_id: int, admin: dict = Depends(get_current_user)):
    """Удалить пользователя (только для админа). Нельзя удалить себя."""
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Доступ запрещён")
    admin_id = int(admin["sub"])
    if user_id == admin_id:
        raise HTTPException(status_code=400, detail="Нельзя удалить себя")
    async with aiosqlite.connect(db.DB_PATH) as conn:
        await conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        await conn.commit()
    return {"ok": True, "deleted_user_id": user_id}


def _history_rows_to_model(rows: list[dict]) -> list[HistoryMessage]:
    out: list[HistoryMessage] = []
    for r in rows:
        out.append(
            HistoryMessage(
                id=int(r["id"]),
                role=r["role"],
                content=r["content"],
                timestamp=r["timestamp"],
                message_type=r.get("message_type", "say"),
            )
        )
    return out


@app.get("/api/history/{session_id}", response_model=HistoryResponse)
async def get_history(session_id: str):
    if not session_id.strip():
        raise HTTPException(status_code=400, detail="session_id required")
    session = await db.get_or_create_session(session_id.strip())
    rows = await db.fetch_messages_for_session(session_id.strip())
    return HistoryResponse(
        messages=_history_rows_to_model(rows),
        genre=session["genre"],
        player_name=session["player_name"],
    )


@app.post("/api/chat", response_model=ChatResponse)
async def post_chat(body: ChatRequest, user: dict | None = Depends(get_current_user_optional)):
    sid = body.session_id.strip()
    # Привязываем сессию к пользователю если залогинен
    user_id = int(user["sub"]) if user else None
    session = await db.get_or_create_session(sid, user_id=user_id)
    system = build_system_prompt(session["genre"], session["player_name"])
    
    raw_message = body.message.strip()
    if body.message_type == "do":
        user_message = f"[ДЕЙСТВИЕ] {raw_message}"
    elif body.message_type == "say":
        user_message = f'[РЕЧЬ] «{raw_message}»'
    else:
        user_message = f"[ИСТОРИЯ] {raw_message}"
    
    await db.insert_message(sid, "user", user_message, message_type=body.message_type)

    recent = await db.fetch_last_n_messages_for_llm(sid)
    history_for_model = db_rows_to_openrouter_messages(recent)

    try:
        reply = await complete_chat(system, history_for_model)
    except LLMError as e:
        logger.warning("chat LLM error: %s", e)
        raise HTTPException(status_code=502, detail="llm_error") from e

    await db.insert_message(
        sid, "assistant", reply.content, reasoning_details=reply.reasoning_details
    )
    return ChatResponse(response=reply.content, session_id=sid)


@app.post("/api/reset", response_model=ResetResponse)
async def post_reset(body: ResetRequest):
    sid = body.session_id.strip()
    session = await db.get_or_create_session(sid)
    await db.delete_messages_for_session(sid)
    system = build_system_prompt(session["genre"], session["player_name"])
    try:
        greeting = await complete_opening(system)
    except LLMError as e:
        logger.warning("reset LLM error: %s", e)
        raise HTTPException(status_code=502, detail="llm_error") from e
    await db.insert_message(
        sid,
        "assistant",
        greeting.content,
        reasoning_details=greeting.reasoning_details,
    )
    return ResetResponse(greeting=greeting.content, session_id=sid)


@app.post("/api/settings", response_model=SettingsResponse)
async def post_settings(body: SettingsRequest):
    sid = body.session_id.strip()
    await db.get_or_create_session(sid)
    name = body.player_name.strip()
    await db.update_session_settings(sid, body.genre, name)
    await db.delete_messages_for_session(sid)
    session = await db.get_session(sid)
    system = build_system_prompt(session["genre"], session["player_name"])
    try:
        greeting = await complete_opening(system)
    except LLMError as e:
        logger.warning("settings LLM error: %s", e)
        raise HTTPException(status_code=502, detail="llm_error") from e
    await db.insert_message(
        sid,
        "assistant",
        greeting.content,
        reasoning_details=greeting.reasoning_details,
    )
    return SettingsResponse(
        greeting=greeting.content,
        session_id=sid,
        genre=session["genre"],
        player_name=session["player_name"],
    )


# ==========================================
# Профиль
# ==========================================

@app.get("/api/profile")
async def get_profile(user: dict = Depends(get_current_user)):
    user_id = int(user["sub"])
    db_user = await db.get_user_by_id(user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    sessions = await db.get_sessions_for_user(user_id)
    session_summaries = [
        SessionSummary(
            id=s["id"],
            created_at=s["created_at"],
            genre=s["genre"],
            player_name=s["player_name"],
        )
        for s in sessions
    ]

    return ProfileResponse(
        user=UserResponse(
            id=db_user["id"],
            username=db_user["username"],
            role=db_user["role"],
            created_at=db_user["created_at"],
        ),
        sessions=session_summaries,
    )


@app.get("/api/profile/sessions")
async def get_profile_sessions(user: dict = Depends(get_current_user)):
    user_id = int(user["sub"])
    sessions = await db.get_sessions_for_user(user_id)
    return [
        SessionSummary(
            id=s["id"],
            created_at=s["created_at"],
            genre=s["genre"],
            player_name=s["player_name"],
        )
        for s in sessions
    ]


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str, user: dict = Depends(get_current_user)):
    """Удалить сессию и все её сообщения/сохранения."""
    user_id = int(user["sub"])
    session = await db.get_session(session_id)
    if session.get("user_id") and session["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="Доступ запрещён")
    # Удаления сообщений и сохранений каскадно через FOREIGN KEY ON DELETE CASCADE
    await db.delete_messages_for_session(session_id)
    async with aiosqlite.connect(db.DB_PATH) as conn:
        await conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        await conn.execute("DELETE FROM saves WHERE session_id = ?", (session_id,))
        await conn.commit()
    return {"ok": True, "deleted_session_id": session_id}


# ==========================================
# Сохранения
# ==========================================

@app.post("/api/saves/{session_id}", response_model=SaveCreateResponse)
async def create_session_save(
    session_id: str,
    user: dict = Depends(get_current_user),
):
    user_id = int(user["sub"])
    # Привязываем сессию к пользователю если ещё не привязана
    await db.get_or_create_session(session_id, user_id=user_id)
    messages = await db.fetch_messages_for_session(session_id)
    snapshot = {
        "session_id": session_id,
        "messages": messages,
        "type": "manual",
    }
    save_id = await db.create_save(session_id, user_id, snapshot, is_autosave=False)
    return SaveCreateResponse(save_id=save_id, session_id=session_id, is_autosave=False)


@app.get("/api/saves/{session_id}", response_model=SaveListResponse)
async def list_session_saves(
    session_id: str,
    user: dict = Depends(get_current_user),
):
    user_id = int(user["sub"])
    saves_rows = await db.get_saves_for_session(session_id, user_id)
    return SaveListResponse(
        saves=[
            SaveInfo(
                id=s["id"],
                session_id=s["session_id"],
                created_at=s["created_at"],
                is_autosave=bool(s["is_autosave"]),
            )
            for s in saves_rows
        ]
    )


@app.post("/api/saves/load/{save_id}", response_model=SaveLoadResponse)
async def load_save_endpoint(
    save_id: int,
    user: dict = Depends(get_current_user),
):
    user_id = int(user["sub"])
    save_data = await db.load_save(save_id)
    if not save_data:
        raise HTTPException(status_code=404, detail="Сохранение не найдено")

    # Проверяем что сессия принадлежит пользователю
    session = await db.get_session(save_data["session_id"])
    if session.get("user_id") and session["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="Доступ запрещён")

    snapshot = save_data["snapshot_data"]
    messages = snapshot.get("messages", [])
    return SaveLoadResponse(
        session_id=save_data["session_id"],
        messages=[
            HistoryMessage(
                id=m["id"],
                role=m["role"],
                content=m["content"],
                timestamp=m["timestamp"],
                message_type=m.get("message_type", "say"),
            )
            for m in messages
        ],
    )


@app.post("/api/saves/restore/{save_id}")
async def restore_save_endpoint(
    save_id: int,
    user: dict = Depends(get_current_user),
):
    """Восстанавливает сессию из сохранения (удаляет текущие сообщения и вставляет из сохранения)."""
    user_id = int(user["sub"])
    save_data = await db.load_save(save_id)
    if not save_data:
        raise HTTPException(status_code=404, detail="Сохранение не найдено")

    session_id = save_data["session_id"]
    session = await db.get_session(session_id)
    if session.get("user_id") and session["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="Доступ запрещён")

    snapshot = save_data["snapshot_data"]
    messages = snapshot.get("messages", [])

    await db.delete_messages_for_session(session_id)

    for m in messages:
        await db.insert_message(
            session_id,
            m["role"],
            m["content"],
            message_type=m.get("message_type", "say"),
        )

    return {"ok": True, "session_id": session_id, "restored_messages": len(messages)}


@app.delete("/api/saves/{save_id}")
async def delete_save(save_id: int, user: dict = Depends(get_current_user)):
    """Удалить сохранение."""
    user_id = int(user["sub"])
    save_data = await db.load_save(save_id)
    if not save_data:
        raise HTTPException(status_code=404, detail="Сохранение не найдено")
    if save_data.get("user_id") and save_data["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="Доступ запрещён")
    async with aiosqlite.connect(db.DB_PATH) as conn:
        await conn.execute("DELETE FROM saves WHERE id = ?", (save_id,))
        await conn.commit()
    return {"ok": True, "deleted_save_id": save_id}
