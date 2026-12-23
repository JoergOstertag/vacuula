"""Record error/alert codes and run statistics robots report.

The web app only shows the robot's *current* error while it is open, and
the codes never reached the log. Here every change of the error or alert
code is logged and stored in the ``robot_event`` table, so it can be looked
up afterwards (GET /api/robot/<serial>/events, the server log).
Gen3 sends one error and one alert code, gen4 a list of errors with a
severity; both end up as rows of kind "error"/"alert" (code None = cleared).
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

# gen4: serial -> {code: severity} of the last peer.state errors list
_last_gen4_errors: dict[str, dict[str, str]] = {}

# gen4 severities shown as an alert (warning card) rather than an error
_GEN4_ALERT_SEVERITIES = ("invalid", "warning")

EVENTS_LIMIT_DEFAULT = 50
EVENTS_LIMIT_MAX = 500

# Fields of a gen3 state message worth keeping next to a code
_CONTEXT_KEYS = ("state", "action", "details", "cleaning")


def _store(serial: str, kind: str, code: str | None, details: dict[str, Any]) -> bool:
    """Store one row; False if the database refused it (already logged)."""
    with get_session() as session:
        return db_commit2(session, RobotEvent(robot=serial, kind=kind, code=code, details=details))


def _forget_on_failure(serial: str, stored: bool) -> None:
    # a row that did not make it into the database must not count as known:
    # dropping the remembered state reloads it from the database next time,
    # so the change is stored again with the next message
    if not stored:
        _last_codes.pop(serial, None)
        _last_gen4_errors.pop(serial, None)


def _stored_codes(serial: str) -> list[tuple[str, str | None, dict[str, Any]]]:
    """(kind, code, details) of the stored error/alert rows, oldest first."""
    with get_session() as session:
        rows = session.execute(
            select(RobotEvent.kind, RobotEvent.code, RobotEvent.details)
            .where(RobotEvent.robot == serial)
            .where(RobotEvent.kind.in_(("error", "alert")))
            .order_by(RobotEvent.at, RobotEvent.id)
        ).all()
    return [(r.kind, r.code, r.details or {}) for r in rows]


def _gen3_last(serial: str) -> dict[str, str | None]:
    """Last error/alert code of a robot; after a server restart taken from
    the database, so a code that is still active is not stored again."""
    if serial not in _last_codes:
        last: dict[str, str | None] = {"error": None, "alert": None}
        for kind, code, _details in _stored_codes(serial):
            last[kind] = code
        _last_codes[serial] = last
    return _last_codes[serial]


def _gen4_last(serial: str) -> dict[str, str]:
    """Gen4 codes still active according to the stored rows (added minus
    cleared), loaded once per server run."""
    if serial not in _last_gen4_errors:
        active: dict[str, str] = {}
        for _kind, code, details in _stored_codes(serial):
            if code:
                active[code] = str(details.get("severity") or "")
            elif details.get("cleared"):
                active.pop(str(details["cleared"]), None)
        _last_gen4_errors[serial] = active
    return _last_gen4_errors[serial]


def note_gen3_message(serial: str, message: dict[str, Any]) -> None:
    """Look at one decoded gen3 message (event or command response) for
    ``error``/``alert`` and record a change of either."""
    if "error" not in message and "alert" not in message:
        return
    last = _gen3_last(serial)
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
        if not _store(serial, kind, code, context):
            _forget_on_failure(serial, False)
            return


def note_gen4_event(serial: str, event: dict[str, Any]) -> None:
    """Look at one gen4 event. ``peer.state`` carries the current list of
    errors (code + severity): a code that appears or goes is recorded.
    ``robots.error_codes`` reports a single code: stored as ``error_code``."""
    service = (event.get("to") or {}).get("service")
    body = event.get("body")
    if not isinstance(body, dict):
        return
    if service == "robots.error_codes":
        code = body.get("code")
        if code:
            logger.warning("Robot %s error code: %s (severity=%s)", serial, code, body.get("severity"))
            _store(serial, "error_code", str(code), body)
        return
    if service != "peer.state" or "errors" not in body:
        return
    current = {
        str(e["code"]): str(e.get("severity") or "")
        for e in (body.get("errors") or [])
        if isinstance(e, dict) and e.get("code")
    }
    last = _gen4_last(serial)
    if current == last:
        return
    _last_gen4_errors[serial] = current
    context = {k: body[k] for k in ("state", "action", "details") if k in body}
    stored = True
    for code, severity in current.items():
        # new code, or the same code with a changed severity
        if last.get(code) == severity:
            continue
        kind = "alert" if severity in _GEN4_ALERT_SEVERITIES else "error"
        logger.warning("Robot %s %s: %s (severity=%s state=%s action=%s)",
                       serial, kind, code, severity, body.get("state"), body.get("action"))
        stored = _store(serial, kind, code, {**context, "severity": severity}) and stored
    for code, severity in last.items():
        if code in current:
            continue
        kind = "alert" if severity in _GEN4_ALERT_SEVERITIES else "error"
        logger.info("Robot %s %s cleared: %s", serial, kind, code)
        stored = _store(serial, kind, None, {**context, "cleared": code, "severity": severity}) and stored
    _forget_on_failure(serial, stored)


def note_security(serial: str, code: str, details: dict[str, Any]) -> None:
    """Login check of a robot that did not fit (see robot_auth)."""
    _store(serial, "security", code, details)


def note_life_stats(serial: str, run_id: str, stats: dict[str, Any] | list[Any] | None) -> None:
    """Store the statistics a gen3 robot posts at the end of a run."""
    logger.info("Robot %s life stats for run %s", serial, run_id)
    _store(serial, "life_stats", None, {"run_id": run_id, "stats": stats})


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
