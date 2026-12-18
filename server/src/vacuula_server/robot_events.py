"""Record error/alert codes and run statistics robots report.

The web app only shows the robot's *current* error while it is open, and
the codes never reached the log. Here every change of the error or alert
code is logged and stored in the ``robot_event`` table, so it can be looked
up afterwards (GET /api/robot/<serial>/events, the server log).
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from vacuula_server.db import db_commit2, get_session
from vacuula_server.models.robot_event import RobotEvent

logger = logging.getLogger(__name__)

# serial -> {"error": code|None, "alert": code|None}, last seen values
_last_codes: dict[str, dict[str, str | None]] = {}

EVENTS_LIMIT_DEFAULT = 50
EVENTS_LIMIT_MAX = 500

# Fields of a gen3 state message worth keeping next to a code
_CONTEXT_KEYS = ("state", "action", "details", "cleaning")


def _store(serial: str, kind: str, code: str | None, details: dict[str, Any]) -> None:
    with get_session() as session:
        db_commit2(session, RobotEvent(robot=serial, kind=kind, code=code, details=details))


def note_gen3_message(serial: str, message: dict[str, Any]) -> None:
    """Look at one decoded gen3 message (event or command response) for
    ``error``/``alert`` and record a change of either."""
    if "error" not in message and "alert" not in message:
        return
    last = _last_codes.setdefault(serial, {"error": None, "alert": None})
    context = {k: message[k] for k in _CONTEXT_KEYS if k in message}
    for kind in ("error", "alert"):
        if kind not in message:
            continue
        code = message.get(kind) or None
        if code == last[kind]:
            continue
        last[kind] = code
        if code:
            logger.warning("Robot %s %s: %s (state=%s action=%s)",
                           serial, kind, code, message.get("state"), message.get("action"))
        else:
            logger.info("Robot %s %s cleared", serial, kind)
        _store(serial, kind, code, context)


def note_life_stats(serial: str, run_id: str, stats: dict[str, Any] | list[Any] | None) -> None:
    """Store the statistics a gen3 robot posts at the end of a run."""
    logger.info("Robot %s life stats for run %s", serial, run_id)
    _store(serial, "life_stats", None, {"run_id": run_id, "stats": stats})


def forget(serial: str) -> None:
    """After a reconnect the robot reports its state anew."""
    _last_codes.pop(serial, None)


def list_events(serial: str, limit: int = EVENTS_LIMIT_DEFAULT) -> list[dict[str, Any]]:
    limit = max(1, min(limit, EVENTS_LIMIT_MAX))
    with get_session() as session:
        rows = session.execute(
            select(RobotEvent)
            .where(RobotEvent.robot == serial)
            .order_by(RobotEvent.at.desc(), RobotEvent.id.desc())
            .limit(limit)
        ).scalars().all()
    return [
        {"id": r.id, "at": r.at, "kind": r.kind, "code": r.code, "details": r.details}
        for r in rows
    ]
