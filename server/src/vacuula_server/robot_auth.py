"""Check robot logins without refusing them (log + note in the robot's events).

Robots name themselves by serial only; nothing stops another device on the
network from using a robot's serial. A full check would refuse such
requests, but the robots' signing scheme is not documented, and a wrong
guess would lock out the real robots. So for now (user decision
2026-12-23: "Log if wrong and Show in UI") this only checks and reports:

- gen3: the D7 signs "NEATOBOT <serial>:<signature>" with RSA (128-byte
  signature in base64, seen 2026-12-23); without the robot's public key
  (only the old Neato cloud had it) that cannot be checked, so it is only
  logged once. A signature in hex is checked as HMAC-SHA256 under the
  robot's stored key, in case other models sign that way.
- gen3 second login: a login for a serial that is connected from another
  address is noted (as for gen4).
- gen3 re-link: POST /links for a known robot with a different secret key
  replaces the key; this is noted (it is how a robot is taken over).
- gen4: robots keep no secret on the server, so the signature cannot be
  checked; a login for a serial that is already connected from another
  address is noted.

A mismatch is stored once per robot and kind per server run, so a robot
that signs in a way we do not know yet does not flood its event list.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import logging
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vacuula_server.handlers.router import RouterHandler

logger = logging.getLogger(__name__)

KIND = "security"

_lock = threading.Lock()
_reported: set[tuple[str, str]] = set()      # (serial, code) noted this run
_matched_layout: dict[str, str] = {}          # serial -> layout seen to match


def rsa_signature_bits(signature: str) -> int | None:
    """Key size if signature looks like an RSA signature in base64, else None."""
    if all(c in "0123456789abcdefABCDEF" for c in signature):
        return None  # hex: an HMAC, not RSA
    try:
        raw = base64.b64decode(signature, validate=True)
    except (binascii.Error, ValueError):
        return None
    return len(raw) * 8 if len(raw) in (128, 256, 384, 512) else None


def _note(serial: str, code: str, details: dict[str, Any], once: bool = True) -> None:
    from vacuula_server import robot_events
    with _lock:
        if once and (serial, code) in _reported:
            return
        _reported.add((serial, code))
    logger.warning("Robot %s: %s %s", serial, code, details)
    robot_events.note_security(serial, code, details)


def _layouts(serial: str, date: str, body: bytes) -> dict[str, bytes]:
    text = body.decode("utf-8", errors="replace")
    return {
        "serial_date_body": f"{serial.lower()}\n{date}\n{text}".encode(),
        "serial_date": f"{serial.lower()}\n{date}\n".encode(),
        "Serial_date_body": f"{serial}\n{date}\n{text}".encode(),
        "body": body,
    }


def signature_matches(serial: str, secret: str, date: str, body: bytes, signature: str) -> str | None:
    """Name of the layout whose HMAC equals signature, or None."""
    want = signature.strip().lower()
    for name, message in _layouts(serial, date, body).items():
        got = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
        if hmac.compare_digest(got, want):
            return name
    return None


def check_gen3_request(req: RouterHandler, serial: str) -> None:
    """Report a gen3 request whose signature does not fit the robot's key.
    Never refuses, never sends a response."""
    try:
        _check_gen3_request(req, serial)
    except Exception:  # noqa: BLE001 - a check must never break the robot's request
        logger.exception("signature check failed for %s", serial)


def _check_gen3_request(req: RouterHandler, serial: str) -> None:
    from vacuula_server.generation import get_gen3_robot_data

    header = req.headers.get("Authorization", "")
    signature = header.split(":", 1)[1] if ":" in header else ""
    path = req.path.split("?", 1)[0]
    if path == "/links":
        return  # the key is set here; see check_gen3_relink
    bits = rsa_signature_bits(signature.strip())
    if bits is not None:
        if _matched_layout.get(serial) != f"rsa{bits}":
            _matched_layout[serial] = f"rsa{bits}"
            logger.info("Robot %s signs with RSA-%d; not checkable without its public key", serial, bits)
        return
    data = get_gen3_robot_data(serial)
    if data is None or not data.password:
        return  # unknown robot: the handlers answer that themselves
    body = req.read_data() or b""
    layout = signature_matches(serial, data.password, req.headers.get("Date", ""), body, signature)
    if layout is not None:
        if _matched_layout.get(serial) != layout:
            _matched_layout[serial] = layout
            logger.info("Robot %s signature ok (layout %s)", serial, layout)
        return
    # what the robot sent, to find its layout (the signature is a keyed hash,
    # not the key; the key itself is never logged)
    logger.debug("Robot %s signature not matched: method=%s path=%s date=%r body_len=%d "
                 "signature=%r content_type=%r", serial, getattr(req, "command", "?"), req.path,
                 req.headers.get("Date"), len(body), signature, req.headers.get("Content-Type"))
    _note(serial, "signature_mismatch", {
        "path": path,
        "ip": req.client_address[0] if req.client_address else None,
        "has_date": bool(req.headers.get("Date")),
        "signature_len": len(signature),
    })


def check_gen3_relink(req: RouterHandler, serial: str, old_secret: str | None, new_secret: str) -> None:
    """A known robot links again with another secret key."""
    if old_secret and old_secret != new_secret:
        _note(serial, "relinked", {
            "ip": req.client_address[0] if req.client_address else None,
        }, once=False)


def check_second_login(serial: str, ip: str | None, previous_ip: str | None) -> None:
    """A login (gen3 or gen4) for a serial that is connected from another address."""
    if previous_ip and ip and previous_ip != ip:
        _note(serial, "second_login", {"ip": ip, "connected_ip": previous_ip}, once=False)


# gen4 name kept for its caller
check_gen4_login = check_second_login
