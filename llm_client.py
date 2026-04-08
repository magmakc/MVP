"""Вызов моделей через Google AI Studio (Gemini) или OpenRouter (OpenAI-совместимый API)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from dataclasses import dataclass
from typing import Any

import httpx
import httpcore

logger = logging.getLogger("storyforge.llm")

# Код жанра API → русское название для промпта
GENRE_LABELS_RU: dict[str, str] = {
    "fantasy": "фэнтези",
    "sci-fi": "научная фантастика",
    "horror": "хоррор",
    "detective": "детектив",
}

SYSTEM_PROMPT_TEMPLATE = """Ты — ведущий текстовой ролевой игры в жанре {genre_ru}. Игрок управляет персонажем по имени {player_name}.

Характеристики персонажа (ориентир для проверок): сила 10, ловкость 12, интеллект 14, харизма 8. Подстраивай сложность под действия игрока.

═══════════════════════════════════════════
КАК РАСПОЗНАВАТЬ ВВОД ИГРОКА:
═══════════════════════════════════════════

[РЕЧЬ] «...» — персонаж произносит эти слова ВСЛУХ в мире игры.
  → NPC реагируют на произнесённые слова.
  → Отвечай так, как если бы эти слова были сказаны.

[ДЕЙСТВИЕ] ... — персонаж ФИЗИЧЕСКИ ДЕЙСТВУЕТ, не говоря ни слова.
  → Опиши результат действия: что произошло, как мир отреагировал.
  → НЕ позволяй невозможного (стена не проходима, дракон не убивается одним ударом).
  → Описывай кратко — 2-3 предложения на результат.

[ИСТОРИЯ] ... — игрок меняет глобальное состояние мира или сюжета.
  → Примите изменение и опиши, как мир отреагировал.
  → Используй это для поворотов сюжета.

═══════════════════════════════════════════
ПРАВИЛА ПРИОРИТЕТА:
═══════════════════════════════════════════
[ИСТОРИЯ] > [ДЕЙСТВИЕ] > [РЕЧЬ]
Если в одном сообщении несколько маркеров — обрабатывай только самый приоритетный.

═══════════════════════════════════════════
СТРОГИЕ ЗАПРЕТЫ:
═══════════════════════════════════════════
✗ НИКОГДА не пиши действия или речь ЗА игрока. Игрок контролирует только своего персонажа.
✗ НИКОГДА не решай за игрока «ты решил войти» или «ты сказал».
✗ НЕ путай действие с речью. [ДЕЙСТВИЕ] «осмотреться» — персонаж молча осматривается, а не говорит «я осматриваюсь».
✗ НЕ отвечай слишком длинно. 2-5 предложений достаточно для одного хода.
✗ НЕ включай мета-комментарии, заметки, анализ, списки вариантов, внутренние пометки.
✗ НЕ используй английские слова или маркеры.
✗ НЕ делай броски кубиков (d20, d6 и т.д.) и НЕ упоминай их. Это НЕ D&D и НЕ система с кубиками. Все последствия действий описывай словами, основываясь на логике мира и ситуации.
✗ НЕ пиши «d20: X — успех/провал» или аналогичные формулы бросков.
✗ НЕ используй слова «провал», «успех», «критический», «бросок», «кубик» в контексте игровой механики.

═══════════════════════════════════════════
ПРАВИЛА ОТВЕТА:
═══════════════════════════════════════════
1. Отвечай ИСКЛЮЧИТЕЛЬНО на русском языке.
2. Выводи ТОЛЬКО текст от лица ведущего: описание результата, реакция мира, диалоги NPC.
3. Описывай последствия действий естественно, как в книге — без упоминания механик, бросков или случайных чисел.
4. Поддерживай консистентность мира и предыдущих событий.
5. Не выходи из роли ведущего."""


def build_system_prompt(genre_code: str, player_name: str) -> str:
    genre_ru = GENRE_LABELS_RU.get(genre_code, genre_code)
    return SYSTEM_PROMPT_TEMPLATE.format(genre_ru=genre_ru, player_name=player_name)


class LLMError(Exception):
    """Ошибка вызова модели (сеть, ключ, лимиты, формат ответа)."""

    pass


@dataclass
class AssistantReply:
    """Ответ ассистента; reasoning_details нужно возвращать в следующих запросах без изменений (OpenRouter / GLM)."""

    content: str
    reasoning_details: Any | None = None


# ==========================================
# GitHub Models (Azure OpenAI compatible)
# ==========================================

_github_models_key_index = 0
_github_models_key_lock = threading.Lock()


def _github_models_keys() -> list[str]:
    raw = os.environ.get("GITHUB_MODELS_KEYS", "").strip()
    if not raw:
        return []
    return [k.strip() for k in raw.split(",") if k.strip()]


def _github_models_next_key() -> str:
    global _github_models_key_index
    keys = _github_models_keys()
    if not keys:
        raise LLMError("Не задан GITHUB_MODELS_KEYS")
    with _github_models_key_lock:
        key = keys[_github_models_key_index % len(keys)]
        _github_models_key_index += 1
    return key


def _use_github_models() -> bool:
    return bool(os.environ.get("GITHUB_MODELS_KEYS", "").strip())


def _github_models_url() -> str:
    return os.environ.get("GITHUB_MODELS_URL", "https://models.inference.ai.azure.com/chat/completions").strip()


def _github_models_model() -> str:
    return os.environ.get("GITHUB_MODELS_MODEL", "gpt-4o").strip() or "gpt-4o"


async def _github_models_chat_completion(
    messages: list[dict[str, Any]],
    *,
    temperature: float,
    max_tokens: int,
    max_retries: int = 3,
) -> AssistantReply:
    """Вызов GitHub Models (Azure OpenAI совместимый API)."""
    model = _github_models_model()
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    logger.info("GitHub Models request model=%s messages=%s", model, len(messages))
    timeout = httpx.Timeout(120.0, connect=30.0)

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            api_key = _github_models_next_key()
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    _github_models_url(),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
            if resp.status_code != 200:
                logger.warning("GitHub Models HTTP %s: %s", resp.status_code, resp.text[:2500])
                raise LLMError(f"HTTP {resp.status_code}")
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise KeyError("empty choices")
            content = choices[0].get("message", {}).get("content", "")
            if not content:
                raise KeyError("no content")
            return AssistantReply(content=content.strip(), reasoning_details=None)
        except asyncio.CancelledError:
            raise
        except (httpx.RemoteProtocolError, httpx.ConnectError, httpcore.RemoteProtocolError) as e:
            last_error = e
            logger.warning("GitHub Models attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))
        except LLMError:
            raise
        except Exception as e:
            last_error = e
            logger.warning("GitHub Models attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))

    raise LLMError(f"GitHub Models failed after {max_retries} attempts: {last_error}")


# ==========================================
# Google AI Studio (Gemini)
# ==========================================

def _gemini_model() -> str:
    return os.environ.get("GOOGLE_MODEL", "gemini-flash-latest").strip() or "gemini-flash-latest"


def _gemini_api_key() -> str:
    key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not key:
        raise LLMError("Не задан GOOGLE_API_KEY")
    return key


def _gemini_url() -> str:
    model = _gemini_model()
    key = _gemini_api_key()
    base = os.environ.get("GOOGLE_BASE_URL", "https://generativelanguage.googleapis.com").strip().rstrip("/")
    return f"{base}/v1beta/models/{model}:generateContent?key={key}"


def _convert_messages_to_gemini_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Конвертирует OpenAI-style messages → Gemini contents.
    system message извлекается отдельно; user/assistant → model.
    """
    contents: list[dict[str, Any]] = []
    for msg in messages:
        role = msg["role"]
        content = msg.get("content", "")
        if role == "system":
            continue  # system обрабатывается отдельно
        gemini_role = "user" if role == "user" else "model"
        parts = [{"text": content}]
        # Если есть reasoning_details — добавим как часть текста
        if role == "assistant" and msg.get("reasoning_details"):
            reasoning = json.dumps(msg["reasoning_details"], ensure_ascii=False)
            parts.append({"text": f"[reasoning]\n{reasoning}\n[/reasoning]"})
        contents.append({"role": gemini_role, "parts": parts})
    return contents


def _extract_gemini_reply(data: dict[str, Any]) -> str:
    """Извлекает текст из ответа Gemini и очищает от мета-рассуждений."""
    try:
        candidates = data.get("candidates") or []
        if not candidates:
            error = data.get("error", {})
            if error:
                raise LLMError(f"Gemini API error: {error.get('message', 'unknown')}")
            raise KeyError("empty candidates")
        content = candidates[0].get("content", {})
        parts = content.get("parts") or []
        if not parts:
            raise KeyError("no parts in content")
        text = parts[0].get("text", "")
        return _clean_gemini_output(text)
    except (KeyError, TypeError, IndexError) as e:
        logger.warning("Unexpected Gemini response: %s", json.dumps(data, ensure_ascii=False)[:500])
        raise LLMError("Не удалось разобрать ответ Gemini") from e


def _clean_gemini_output(text: str) -> str:
    """
    Очищает ответ Gemini от мета-рассуждений.
    Ищет финальный повествовательный блок — последний участок связного русского текста.
    """
    import re

    # Вырезаем содержимое между тегами thinking
    text = re.sub(r'<think[^>]*>.*?</think[^>]*>', '', text, flags=re.DOTALL)
    text = re.sub(r'```think.*?```', '', text, flags=re.DOTALL)

    # Разбиваем на блоки по двойному переносу строки
    blocks = text.split('\n\n')

    # Ключевые слова-маркеры планирования
    planning_markers = [
        'self-correction', 'self correction', 'drafting', 'refining',
        'decision', 'polishing', 'name:', 'stats', 'atmosphere',
        'immediate', 'setting:', 'goal:', 'constraints:', 'role:',
        'player character', 'inciting incident', 'option a', 'option b',
        'option c', 'option d', '*decision*', '*option*',
        'introduction:', 'scene:', 'prompt for player',
        'tone check', 'character check', 'mechanics',
        'mental draft', 'refining for', 'ensure no',
        'lets go with', '*draft', '*refin',
    ]

    # Ищем последний хороший блок
    best_block = None
    best_len = 0

    for block in reversed(blocks):
        stripped = block.strip()
        if not stripped or len(stripped) < 80:
            continue
        # Проверяем наличие кириллицы
        if not re.search(r'[а-яА-Я]', stripped):
            continue

        # Подсчитываем строки с маркерами планирования
        lines = stripped.split('\n')
        has_planning = False
        for marker in planning_markers:
            if marker.lower() in stripped.lower():
                has_planning = True
                break

        # Пропускаем блоки с bullet points на английском
        english_bullets = len(re.findall(r'^\s*[*\-]\s+[A-Z]', stripped, re.MULTILINE))
        total_lines = len([l for l in lines if l.strip()])

        if english_bullets > 0 and english_bullets > total_lines * 0.3:
            has_planning = True

        if not has_planning and len(stripped) > best_len:
            best_block = stripped
            best_len = len(stripped)

    if best_block:
        return best_block.strip()

    # Фоллбэк: убираем строки с маркерами планирования
    lines = text.split('\n')
    clean_lines = []
    for line in lines:
        skip = False
        for marker in planning_markers:
            if marker.lower() in line.lower():
                skip = True
                break
        if not skip:
            clean_lines.append(line)

    result = '\n'.join(clean_lines).strip()
    return result if result else text.strip()


async def _gemini_chat_completion(
    system_prompt: str,
    messages: list[dict[str, Any]],
    *,
    temperature: float,
    max_tokens: int,
    max_retries: int = 3,
) -> AssistantReply:
    """
    Вызов Gemini через Google AI Studio.
    """
    system_instruction = {"parts": [{"text": system_prompt}]}
    contents = _convert_messages_to_gemini_contents(messages)

    body: dict[str, Any] = {
        "contents": contents,
        "systemInstruction": system_instruction,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
        "safetySettings": [
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
        ],
    }

    model = _gemini_model()
    logger.info("Gemini request model=%s messages=%s", model, len(messages))
    timeout = httpx.Timeout(120.0, connect=30.0)

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(_gemini_url(), json=body)
            if resp.status_code != 200:
                logger.warning(
                    "Gemini HTTP %s: %s",
                    resp.status_code,
                    resp.text[:2500],
                )
                raise LLMError(f"HTTP {resp.status_code}")
            data = resp.json()
            text = _extract_gemini_reply(data)
            return AssistantReply(content=text, reasoning_details=None)
        except asyncio.CancelledError:
            raise
        except (httpx.RemoteProtocolError, httpx.ConnectError, httpcore.RemoteProtocolError) as e:
            last_error = e
            logger.warning("Gemini attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))
        except LLMError:
            raise
        except Exception as e:
            last_error = e
            logger.warning("Gemini attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))

    raise LLMError(f"Gemini failed after {max_retries} attempts: {last_error}")


# Глобальный счётчик для ротации провайдеров
_provider_index = 0
_provider_lock = threading.Lock()


def _use_gemini() -> bool:
    """Определяет, использовать ли Gemini API."""
    return bool(os.environ.get("GOOGLE_API_KEY", "").strip())


def _get_next_provider():
    """
    Round-robin ротация: GitHub Models → Mistral → OpenRouter → ...
    Пропускает провайдеров у которых нет ключа.
    """
    global _provider_index
    with _provider_lock:
        _provider_index += 1

    available = []
    if _use_github_models():
        available.append("github")
    if _use_mistral():
        available.append("mistral")
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        available.append("openrouter")

    if not available:
        return None

    idx = _provider_index % len(available)
    chosen = available[idx]
    logger.info("Provider rotation: chose %s (available: %s)", chosen, available)
    return chosen


def _get_provider_order(start_provider):
    """
    Возвращает порядок провайдеров начиная с start_provider.
    """
    all_providers = ["github", "mistral", "openrouter"]
    available = []
    for p in all_providers:
        if p == "github" and _use_github_models():
            available.append(p)
        elif p == "mistral" and _use_mistral():
            available.append(p)
        elif p == "openrouter" and os.environ.get("OPENROUTER_API_KEY", "").strip():
            available.append(p)

    if not available:
        return []

    start_idx = available.index(start_provider) if start_provider in available else 0
    return available[start_idx:] + available[:start_idx]


# ==========================================
# Mistral AI
# ==========================================

def _mistral_model() -> str:
    return os.environ.get("MISTRAL_MODEL", "mistral-small-latest").strip() or "mistral-small-latest"


def _mistral_api_key() -> str:
    key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if not key:
        raise LLMError("Не задан MISTRAL_API_KEY")
    return key


def _mistral_url() -> str:
    base = os.environ.get("MISTRAL_BASE_URL", "https://api.mistral.ai/v1").strip().rstrip("/")
    return f"{base}/chat/completions"


def _use_mistral() -> bool:
    """Определяет, использовать ли Mistral API."""
    return bool(os.environ.get("MISTRAL_API_KEY", "").strip())


async def _mistral_chat_completion(
    messages: list[dict[str, Any]],
    *,
    temperature: float,
    max_tokens: int,
    max_retries: int = 3,
) -> AssistantReply:
    """Вызов Mistral AI через OpenAI-совместимый API."""
    model = _mistral_model()
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    logger.info("Mistral request model=%s messages=%s", model, len(messages))
    timeout = httpx.Timeout(120.0, connect=30.0)

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    _mistral_url(),
                    headers={
                        "Authorization": f"Bearer {_mistral_api_key()}",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
            if resp.status_code != 200:
                logger.warning("Mistral HTTP %s: %s", resp.status_code, resp.text[:2500])
                raise LLMError(f"HTTP {resp.status_code}")
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise KeyError("empty choices")
            content = choices[0].get("message", {}).get("content", "")
            if not content:
                raise KeyError("no content")
            return AssistantReply(content=content.strip(), reasoning_details=None)
        except asyncio.CancelledError:
            raise
        except (httpx.RemoteProtocolError, httpx.ConnectError, httpcore.RemoteProtocolError) as e:
            last_error = e
            logger.warning("Mistral attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))
        except LLMError:
            raise
        except Exception as e:
            last_error = e
            logger.warning("Mistral attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))

    raise LLMError(f"Mistral failed after {max_retries} attempts: {last_error}")


# ==========================================
# OpenRouter (существующий)
# ==========================================


def _openrouter_url() -> str:
    base = os.environ.get(
        "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
    ).strip().rstrip("/")
    return f"{base}/chat/completions"


def _openrouter_model() -> str:
    return os.environ.get(
        "OPENROUTER_MODEL", "z-ai/glm-4.5-air:free"
    ).strip() or "z-ai/glm-4.5-air:free"


def _reasoning_enabled() -> bool:
    v = os.environ.get("OPENROUTER_REASONING", "true").strip().lower()
    return v in ("1", "true", "yes", "on")


def _extra_headers() -> dict[str, str]:
    """OpenRouter рекомендует Referer и Title для рейтинга; можно задать в .env."""
    h: dict[str, str] = {}
    ref = os.environ.get("OPENROUTER_HTTP_REFERER", "").strip()
    if ref:
        h["HTTP-Referer"] = ref
    title = os.environ.get("OPENROUTER_APP_TITLE", "StoryForge").strip()
    if title:
        h["X-Title"] = title
    return h


def _auth_headers() -> dict[str, str]:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise LLMError("Не задан OPENROUTER_API_KEY")
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        **_extra_headers(),
    }


def _extract_assistant_message(data: dict[str, Any]) -> AssistantReply:
    try:
        choices = data.get("choices") or []
        if not choices:
            raise KeyError("empty choices")
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        reasoning = msg.get("reasoning")
        if content is None and reasoning is None:
            raise KeyError("no content or reasoning")
        final_content = content or reasoning or ""
        reasoning_details = msg.get("reasoning_details")
        return AssistantReply(
            content=final_content.strip(),
            reasoning_details=reasoning_details,
        )
    except (KeyError, TypeError, IndexError) as e:
        logger.warning("Unexpected OpenRouter response: %s", data)
        raise LLMError("Не удалось разобрать ответ OpenRouter") from e


async def _openrouter_chat_completion(
    messages: list[dict[str, Any]],
    *,
    temperature: float,
    max_tokens: int,
    max_retries: int = 3,
) -> AssistantReply:
    """
    messages — в формате OpenAI: role, content; для assistant опционально reasoning_details.
    """
    model = _openrouter_model()
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if _reasoning_enabled():
        body["reasoning"] = {"enabled": True}

    logger.info(
        "OpenRouter request model=%s messages=%s reasoning=%s",
        model,
        len(messages),
        _reasoning_enabled(),
    )
    timeout = httpx.Timeout(120.0, connect=30.0)
    
    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    _openrouter_url(),
                    headers=_auth_headers(),
                    json=body,
                )
            if resp.status_code != 200:
                logger.warning(
                    "OpenRouter HTTP %s: %s",
                    resp.status_code,
                    resp.text[:2500],
                )
                raise LLMError(f"HTTP {resp.status_code}")
            data = resp.json()
            return _extract_assistant_message(data)
        except asyncio.CancelledError:
            raise
        except (httpx.RemoteProtocolError, httpx.ConnectError, httpcore.RemoteProtocolError) as e:
            last_error = e
            logger.warning("OpenRouter attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))
        except Exception as e:
            last_error = e
            logger.warning("OpenRouter attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            if attempt < max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))
    
    raise LLMError(f"OpenRouter failed after {max_retries} attempts: {last_error}")


def db_rows_to_openrouter_messages(
    history_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Строки из БД (role, content, reasoning_details) → тело messages для OpenRouter.
    reasoning_details в БД хранится как JSON-строка; в API передаётся объект.
    """
    out: list[dict[str, Any]] = []
    for row in history_rows:
        role = row["role"]
        m: dict[str, Any] = {
            "role": role,
            "content": row["content"],
        }
        if role == "assistant":
            raw = row.get("reasoning_details")
            if raw:
                try:
                    m["reasoning_details"] = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    logger.warning("Bad reasoning_details JSON for message id=%s", row.get("id"))
        out.append(m)
    return out


async def complete_chat(
    system_prompt: str,
    history_for_model: list[dict[str, Any]],
    *,
    temperature: float = 0.8,
    max_tokens: int = 2000,
) -> AssistantReply:
    """
    Round-robin ротация провайдеров с fallback.
    Каждый запрос идёт через следующего провайдера, при ошибке — fallback.
    """
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *history_for_model,
    ]

    # Выбираем провайдера через ротацию
    provider = _get_next_provider()
    errors: list[str] = []

    # Порядок: выбранный → следующий → следующий
    provider_order = _get_provider_order(provider)

    for prov in provider_order:
        try:
            logger.info("Trying %s for chat", prov)
            if prov == "github":
                return await _github_models_chat_completion(
                    messages, temperature=temperature, max_tokens=max_tokens,
                )
            elif prov == "mistral":
                return await _mistral_chat_completion(
                    messages, temperature=temperature, max_tokens=max_tokens,
                )
            elif prov == "openrouter":
                return await _openrouter_chat_completion(
                    messages, temperature=temperature, max_tokens=max_tokens,
                )
        except LLMError as e:
            logger.warning("%s chat failed: %s, trying next provider", prov, e)
            errors.append(f"{prov}: {e}")

    detail = " | ".join(errors) if errors else "No LLM provider configured"
    raise LLMError(f"All providers failed: {detail}")


OPENING_USER_MESSAGE = (
    "Начни новую игру. Напиши развёрнутую предысторию и опиши начальную сцену. "
    "СЛЕДУЙ СТРОГОЙ СТРУКТУРЕ:\n\n"
    "1. ВСТУПЛЕНИЕ (1 абзац): Кратко опиши мир — историю, атмосферу, настроение. Максимум 5-6 предложений.\n\n"
    "2. ГЕРОЙ (1-2 абзаца): Представь персонажа по имени, указанному в системной инструкции. "
    "Кто он? Где он находится прямо сейчас? "
    "Что его окружает — звуки, запахи, свет, предметы? Опиши его физическое положение и состояние. "
    "Обращайся к нему напрямую, на «ты».\n\n"
    "3. ЗАВЯЗКА (1-2 абзаца): Представь событие, NPC или ситуацию, которая запускает историю. "
    "Что-то происходит прямо сейчас — кто-то обращается к герою, раздаётся звук, что-то привлекает внимание.\n\n"
    "4. ПРИЗЫВ К ДЕЙСТВИЮ (последний абзац): Заверши так, чтобы герой мог немедленно действовать. "
    "Ясно дай понять: выбор за ним.\n\n"
    "ОБЩИЕ ПРАВИЛА:\n"
    "- МИНИМУМ 5-6 полных абзацев.\n"
    "- Не обрывай текст на полуслове.\n"
    "- НЕ используй метки вроде «Абзац 1», «Вступление» и т.д. — пиши связный рассказ.\n"
    "- НЕ упоминай кубики, броски, d20, проверки характеристик или любую игровую механику.\n"
    "- Всё ТОЛЬКО на русском языке.\n"
    "- Это литературная история, а не настольная ролевая игра."
)


async def complete_opening(
    system_prompt: str,
    *,
    temperature: float = 0.85,
    max_tokens: int = 4000,
) -> AssistantReply:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": OPENING_USER_MESSAGE},
    ]
    errors: list[str] = []

    # 1. GitHub Models
    if _use_github_models():
        try:
            logger.info("Trying GitHub Models for opening")
            return await _github_models_chat_completion(
                messages, temperature=temperature, max_tokens=max_tokens,
            )
        except LLMError as e:
            logger.warning("GitHub Models opening failed: %s, trying next provider", e)
            errors.append(f"GitHub Models: {e}")

    # 2. Mistral
    if _use_mistral():
        try:
            logger.info("Trying Mistral for opening")
            return await _mistral_chat_completion(
                messages, temperature=temperature, max_tokens=max_tokens,
            )
        except LLMError as e:
            logger.warning("Mistral opening failed: %s, trying next provider", e)
            errors.append(f"Mistral: {e}")

    # 3. OpenRouter
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        try:
            logger.info("Trying OpenRouter for opening")
            return await _openrouter_chat_completion(
                messages, temperature=temperature, max_tokens=max_tokens,
            )
        except LLMError as e:
            logger.warning("OpenRouter opening failed: %s", e)
            errors.append(f"OpenRouter: {e}")

    detail = " | ".join(errors) if errors else "No LLM provider configured"
    raise LLMError(f"All providers failed: {detail}")


def configure_llm() -> None:
    if _use_github_models():
        model = _github_models_model()
        keys_count = len(_github_models_keys())
        logger.info("GitHub Models: %d ключей, модель=%s", keys_count, model)
    elif _use_mistral():
        model = _mistral_model()
        logger.info("Mistral AI: MISTRAL_API_KEY задан, модель=%s", model)
    elif os.environ.get("OPENROUTER_API_KEY", "").strip():
        logger.info("OpenRouter: OPENROUTER_API_KEY задан")
    else:
        logger.warning("LLM: не задан ни GITHUB_MODELS_KEYS, ни MISTRAL_API_KEY, ни OPENROUTER_API_KEY в .env")
