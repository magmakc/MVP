"""Асинхронный слой SQLite для сессий, сообщений, пользователей и сохранений."""

from __future__ import annotations

import json
from typing import Any

import aiosqlite
import os
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "storyforge.db"

DEFAULT_GENRE = "fantasy"
DEFAULT_PLAYER_NAME = "Авантюрист"

# Последние N сообщений для контекста LLM (пары реплик user/assistant)
LLM_CONTEXT_MESSAGE_LIMIT = 20

# Интервал автосохранения (минуты)
AUTOSAVE_INTERVAL = int(os.environ.get("AUTOSAVE_INTERVAL_MINUTES", "30"))


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        # Таблица пользователей
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
                created_at TEXT NOT NULL
            )
            """
        )
        # Таблица сессий
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id INTEGER,
                created_at TEXT NOT NULL,
                genre TEXT NOT NULL,
                player_name TEXT NOT NULL,
                character_stats TEXT,
                inventory TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            )
            """
        )
        # Таблица сообщений
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                message_type TEXT NOT NULL DEFAULT 'say',
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )
            """
        )
        # Таблица сохранений
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS saves (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                user_id INTEGER,
                snapshot_data TEXT NOT NULL,
                created_at TEXT NOT NULL,
                is_autosave INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            )
            """
        )
        await db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_messages_session_time
            ON messages (session_id, timestamp)
            """
        )
        await db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_saves_session
            ON saves (session_id)
            """
        )
        await db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_user
            ON sessions (user_id)
            """
        )
        await _migrate_add_user_id_to_sessions(db)
        await _migrate_add_character_and_inventory_to_sessions(db)
        await _migrate_messages_reasoning_column(db)
        await _migrate_messages_type_column(db)
        await _ensure_default_admin(db)
        await db.commit()


async def _migrate_messages_type_column(db: aiosqlite.Connection) -> None:
    """Добавляет колонку message_type для типов сообщений (say/do/story)."""
    cur = await db.execute("PRAGMA table_info(messages)")
    rows = await cur.fetchall()
    columns = {r[1] for r in rows}
    if "message_type" not in columns:
        await db.execute(
            "ALTER TABLE messages ADD COLUMN message_type TEXT NOT NULL DEFAULT 'say'"
        )


async def _migrate_messages_reasoning_column(db: aiosqlite.Connection) -> None:
    """Добавляет колонку reasoning_details для OpenRouter (сохранение цепочки reasoning)."""
    cur = await db.execute("PRAGMA table_info(messages)")
    rows = await cur.fetchall()
    columns = {r[1] for r in rows}
    if "reasoning_details" not in columns:
        await db.execute(
            "ALTER TABLE messages ADD COLUMN reasoning_details TEXT"
        )


async def get_or_create_session(session_id: str) -> dict[str, str]:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, created_at, genre, player_name FROM sessions WHERE id = ?",
            (session_id,),
        )
        row = await cur.fetchone()
        if row:
            return dict(row)
        now = _utc_now_iso()
        await db.execute(
            """
            INSERT INTO sessions (id, created_at, genre, player_name)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, now, DEFAULT_GENRE, DEFAULT_PLAYER_NAME),
        )
        await db.commit()
        return {
            "id": session_id,
            "created_at": now,
            "genre": DEFAULT_GENRE,
            "player_name": DEFAULT_PLAYER_NAME,
        }


async def update_session_settings(
    session_id: str, genre: str, player_name: str
) -> dict[str, str]:
    await get_or_create_session(session_id)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute(
            """
            UPDATE sessions SET genre = ?, player_name = ?
            WHERE id = ?
            """,
            (genre, player_name, session_id),
        )
        await db.commit()
    return await get_session(session_id)


async def get_session(session_id: str) -> dict[str, str]:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, created_at, genre, player_name FROM sessions WHERE id = ?",
            (session_id,),
        )
        row = await cur.fetchone()
        if not row:
            raise KeyError("session not found")
        return dict(row)


async def delete_messages_for_session(session_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        await db.commit()


async def insert_message(
    session_id: str,
    role: str,
    content: str,
    *,
    reasoning_details: Any | None = None,
    message_type: str = "say",
) -> int:
    ts = _utc_now_iso()
    rd_json: str | None = None
    if reasoning_details is not None:
        rd_json = json.dumps(reasoning_details, ensure_ascii=False)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        cur = await db.execute(
            """
            INSERT INTO messages (session_id, role, content, timestamp, reasoning_details, message_type)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (session_id, role, content, ts, rd_json, message_type),
        )
        await db.commit()
        return int(cur.lastrowid)


async def fetch_messages_for_session(session_id: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, session_id, role, content, timestamp, reasoning_details, message_type
            FROM messages
            WHERE session_id = ?
            ORDER BY timestamp ASC, id ASC
            """,
            (session_id,),
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def fetch_last_n_messages_for_llm(
    session_id: str, limit: int = LLM_CONTEXT_MESSAGE_LIMIT
) -> list[dict]:
    """Последние N сообщений в хронологическом порядке для контекста модели."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, role, content, timestamp, reasoning_details
            FROM messages
            WHERE session_id = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (session_id, limit),
        )
        rows = await cur.fetchall()
        chronological = list(reversed([dict(r) for r in rows]))
        return chronological


# ==========================================
# Пользователи
# ==========================================

async def create_user(username: str, password_hash: str, role: str = "user") -> int:
    """Создаёт нового пользователя. Возвращает id."""
    now = _utc_now_iso()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, password_hash, role, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (username, password_hash, role, now),
        )
        await db.commit()
        return int(cur.lastrowid)


async def get_user_by_username(username: str) -> dict | None:
    """Получает пользователя по имени."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, username, password_hash, role, created_at FROM users WHERE username = ?",
            (username,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_user_by_id(user_id: int) -> dict | None:
    """Получает пользователя по ID."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, username, role, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def list_users() -> list[dict]:
    """Возвращает список всех пользователей (без хешей паролей)."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, username, role, created_at FROM users ORDER BY id ASC"
        )
        return [dict(r) for r in await cur.fetchall()]


# ==========================================
# Сессии с привязкой к пользователю
# ==========================================

async def get_or_create_session(
    session_id: str, user_id: int | None = None
) -> dict[str, str]:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, created_at, genre, player_name, user_id FROM sessions WHERE id = ?",
            (session_id,),
        )
        row = await cur.fetchone()
        if row:
            result = dict(row)
            # Обновляем user_id если передан и был NULL
            if user_id and result.get("user_id") is None:
                await db.execute(
                    "UPDATE sessions SET user_id = ? WHERE id = ?",
                    (user_id, session_id),
                )
                await db.commit()
                result["user_id"] = user_id
            return result
        now = _utc_now_iso()
        await db.execute(
            """
            INSERT INTO sessions (id, user_id, created_at, genre, player_name)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, user_id, now, DEFAULT_GENRE, DEFAULT_PLAYER_NAME),
        )
        await db.commit()
        return {
            "id": session_id,
            "user_id": user_id,
            "created_at": now,
            "genre": DEFAULT_GENRE,
            "player_name": DEFAULT_PLAYER_NAME,
        }


async def get_sessions_for_user(user_id: int) -> list[dict]:
    """Возвращает все сессии пользователя."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, created_at, genre, player_name
            FROM sessions
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (user_id,),
        )
        return [dict(r) for r in await cur.fetchall()]


async def update_session_character(
    session_id: str, character_stats: dict, inventory: list
) -> None:
    """Обновляет характеристики и инвентарь персонажа в сессии."""
    stats_json = json.dumps(character_stats, ensure_ascii=False)
    inv_json = json.dumps(inventory, ensure_ascii=False)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE sessions SET character_stats = ?, inventory = ?
            WHERE id = ?
            """,
            (stats_json, inv_json, session_id),
        )
        await db.commit()


# ==========================================
# Сохранения
# ==========================================

async def create_save(
    session_id: str,
    user_id: int | None,
    snapshot_data: dict,
    is_autosave: bool = False,
) -> int:
    """Создаёт сохранение."""
    now = _utc_now_iso()
    snapshot_json = json.dumps(snapshot_data, ensure_ascii=False)
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            INSERT INTO saves (session_id, user_id, snapshot_data, created_at, is_autosave)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, user_id, snapshot_json, now, int(is_autosave)),
        )
        await db.commit()
        return int(cur.lastrowid)


async def get_saves_for_session(
    session_id: str, user_id: int | None = None
) -> list[dict]:
    """Возвращает все сохранения сессии."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        query = "SELECT id, session_id, user_id, created_at, is_autosave FROM saves WHERE session_id = ?"
        params: list = [session_id]
        if user_id:
            query += " AND (user_id = ? OR user_id IS NULL)"
            params.append(user_id)
        query += " ORDER BY created_at DESC"
        cur = await db.execute(query, params)
        return [dict(r) for r in await cur.fetchall()]


async def load_save(save_id: int) -> dict | None:
    """Загружает данные сохранения."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, session_id, snapshot_data, created_at, is_autosave FROM saves WHERE id = ?",
            (save_id,),
        )
        row = await cur.fetchone()
        if not row:
            return None
        result = dict(row)
        result["snapshot_data"] = json.loads(result["snapshot_data"])
        return result


async def autosave_all_active_sessions() -> int:
    """Автосохраняет все активные сессии (с сообщениями за последний час)."""
    from datetime import timedelta

    threshold = (
        datetime.now(timezone.utc) - timedelta(minutes=AUTOSAVE_INTERVAL)
    ).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT DISTINCT s.id as session_id, s.user_id
            FROM sessions s
            INNER JOIN messages m ON m.session_id = s.id
            WHERE m.timestamp > ?
            """,
            (threshold,),
        )
        active_sessions = [dict(r) for r in await cur.fetchall()]

    count = 0
    for session in active_sessions:
        messages = await fetch_messages_for_session(session["session_id"])
        snapshot = {
            "session_id": session["session_id"],
            "messages": messages,
            "type": "autosave",
        }
        await create_save(
            session["session_id"],
            session.get("user_id"),
            snapshot,
            is_autosave=True,
        )
        count += 1

    return count


# ==========================================
# Миграции
# ==========================================


async def _migrate_add_user_id_to_sessions(db: aiosqlite.Connection) -> None:
    """Добавляет колонку user_id в sessions."""
    cur = await db.execute("PRAGMA table_info(sessions)")
    rows = await cur.fetchall()
    columns = {r[1] for r in rows}
    if "user_id" not in columns:
        await db.execute("ALTER TABLE sessions ADD COLUMN user_id INTEGER")


async def _migrate_add_character_and_inventory_to_sessions(db: aiosqlite.Connection) -> None:
    """Добавляет колонки character_stats и inventory в sessions."""
    cur = await db.execute("PRAGMA table_info(sessions)")
    rows = await cur.fetchall()
    columns = {r[1] for r in rows}
    if "character_stats" not in columns:
        await db.execute("ALTER TABLE sessions ADD COLUMN character_stats TEXT")
    if "inventory" not in columns:
        await db.execute("ALTER TABLE sessions ADD COLUMN inventory TEXT")


async def _ensure_default_admin(db: aiosqlite.Connection) -> None:
    """Создаёт дефолтного админа если нет пользователей."""
    cur = await db.execute("SELECT COUNT(*) FROM users")
    row = await cur.fetchone()
    if row and row[0] == 0:
        from auth import hash_password

        now = _utc_now_iso()
        hashed = hash_password("admin")
        await db.execute(
            """
            INSERT INTO users (username, password_hash, role, created_at)
            VALUES (?, ?, ?, ?)
            """,
            ("admin", hashed, "admin", now),
        )
