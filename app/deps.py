"""Shared request dependencies."""
from fastapi import Request

from .db import connect


def get_conn(request: Request):
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
