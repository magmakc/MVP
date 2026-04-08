"""Фоновая задача автосохранения."""

from __future__ import annotations

import asyncio
import logging

import database as db

logger = logging.getLogger("storyforge.saves")


async def autosave_loop() -> None:
    """Бесконечный цикл автосохранения."""
    interval_seconds = db.AUTOSAVE_INTERVAL * 60
    logger.info(
        "Autosave loop started (interval: %d minutes)", db.AUTOSAVE_INTERVAL
    )
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            count = await db.autosave_all_active_sessions()
            if count > 0:
                logger.info("Autosaved %d active session(s)", count)
        except asyncio.CancelledError:
            logger.info("Autosave loop cancelled")
            raise
        except Exception:
            logger.exception("Autosave iteration failed")
