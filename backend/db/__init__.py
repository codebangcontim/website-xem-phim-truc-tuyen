"""Lớp truy cập CSDL (SQLAlchemy) cho CineMatch - Task A2."""

from backend.db.database import Base, get_db, get_engine, session_scope
from backend.db.models import Impression, Interaction

__all__ = ["Base", "get_db", "get_engine", "session_scope", "Impression", "Interaction"]
