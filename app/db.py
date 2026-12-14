"""Logs every /ask request to a SQLite table so latency can be analysed with SQL."""
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.getenv("DB_PATH", "requests.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT    NOT NULL,   -- UTC, ISO 8601
    question     TEXT    NOT NULL,
    latency_ms   REAL    NOT NULL,
    image_w      INTEGER NOT NULL,
    image_h      INTEGER NOT NULL,
    answer_chars INTEGER NOT NULL,
    model        TEXT    NOT NULL
)
"""


def connect():
    return sqlite3.connect(DB_PATH)


def init():
    """Create the table if it doesn't exist. Called once when the server starts."""
    with connect() as con:
        con.execute(SCHEMA)


def log_request(question, latency_ms, image_w, image_h, answer_chars, model):
    # Values go in as parameters (the ? marks), never pasted into the SQL string,
    # so a question containing quotes or SQL can't change the statement
    with connect() as con:
        con.execute(
            "INSERT INTO requests (ts, question, latency_ms, image_w, image_h, answer_chars, model) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), question, latency_ms,
             image_w, image_h, answer_chars, model),
        )
