from __future__ import annotations

import time
from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from vacuula_server.db import Base


class RobotEvent(Base):
    """Noteworthy things a robot reported, kept so they can be looked at
    later: error/alert codes (only when they change) and run statistics."""

    __tablename__ = "robot_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    robot: Mapped[str] = mapped_column(String, ForeignKey("robot.serial", ondelete='CASCADE'), nullable=False, index=True)
    at: Mapped[int] = mapped_column(Integer, nullable=False, default=lambda: int(time.time()))
    kind: Mapped[str] = mapped_column(String, nullable=False)          # "error", "alert", "life_stats", "error_code" (gen4)
    code: Mapped[str | None] = mapped_column(String, nullable=True)    # e.g. "lds_missed_packets", None = cleared
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
