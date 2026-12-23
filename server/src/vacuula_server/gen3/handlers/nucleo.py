from __future__ import annotations
import logging
import socket
from vacuula_server.gen3.commands import send_chunk, build_heartbeat
from vacuula_server.state import robot_connections
from vacuula_server.handlers.events import notify_robots_changed
from vacuula_server.gen3.utils import get_robot_serial
from vacuula_server.db import get_session
from vacuula_server.gen3.event_handler import robot_data
from vacuula_server.models.robot import Robot
from sqlalchemy import select
from typing import TYPE_CHECKING
from vacuula_server.generation import get_gen3_robot_data, get_robot_by_serial, Generation
from vacuula_server.conn import RobotConn, Gen2Gen3Conn
if TYPE_CHECKING:
    from vacuula_server.handlers.router import RouterHandler

from vacuula_server.robot_auth import check_second_login

logger = logging.getLogger(__name__)

# two missed robot heartbeats (the robot sends one every 30 s)
NUCLEO_READ_TIMEOUT_S = 60

def nucleo_init(req: RouterHandler) -> None:
    """POST /vendors/neato/login - robot commands"""
    if not (serial := get_robot_serial(req)): return

    if not (gen3_data := get_gen3_robot_data(serial)):
        req.send_not_found("Robot not found")
        return

    sock = req.connection
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    if hasattr(socket, "TCP_USER_TIMEOUT"):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 20_000)
    sock.settimeout(NUCLEO_READ_TIMEOUT_S)

    req.send_response(200)
    req.send_header("Transfer-Encoding", "chunked")
    req.send_header("Connection", "close")
    req.end_headers()

    send_chunk(req.wfile, build_heartbeat())
    conn = RobotConn(serial, Generation.GEN3, Gen2Gen3Conn(gen3_data.password, req.wfile))
    # report only: someone else logging in with this serial while it is connected
    previous = robot_connections.get(serial)
    previous_ip = getattr(previous, "ip", None) if previous is not None else None
    conn.ip = req.client_address[0] if req.client_address else None
    check_second_login(serial, conn.ip, previous_ip)
    robot_connections[serial] = conn
    logger.info("Robot %s connected", serial)
    notify_robots_changed()

    try:
        while True:
            data = req.rfile.readline()
            if not data:
                break
            robot_data(serial, data)
    except TimeoutError:
        # the robot sends a heartbeat every 30 s; 60 s of silence means it
        # dropped off (Wi-Fi), it logs in again by itself (log 2026-12-22/23)
        logger.info("Robot %s sent nothing for %d s, closing its connection", serial, NUCLEO_READ_TIMEOUT_S)
    except Exception:
        logger.exception("Robot %s connection failed", serial)
    finally:
        if robot_connections.get(serial) is conn:
            del robot_connections[serial]
            logger.info("Robot %s disconnected", serial)
            notify_robots_changed()
