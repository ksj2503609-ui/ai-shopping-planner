"""실행 이벤트를 세션별 SQLite 로그로 저장하고 관리한다."""

import json
import logging
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from agent.events import subscribe


DEFAULT_LOG_PATH = Path(__file__).resolve().parents[1] / "execution_logs.sqlite3"
_logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS execution_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS execution_events_session_order
    ON execution_events (session_id, id);
"""


class LoggingAgent:
    def __init__(self, db_path=DEFAULT_LOG_PATH):
        self.db_path = Path(db_path)

    @contextmanager
    def _database(self):
        with closing(sqlite3.connect(self.db_path, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            db.executescript(_SCHEMA)
            with db:
                yield db

    def list_sessions(self):
        """최근 이벤트가 기록된 세션부터 목록과 집계 값을 반환한다."""
        with self._database() as db:
            rows = db.execute(
                """
                SELECT session_id, COUNT(DISTINCT run_id) AS run_count,
                       COUNT(*) AS event_count, MIN(timestamp) AS first_event_at,
                       MAX(timestamp) AS last_event_at
                FROM execution_events
                GROUP BY session_id
                ORDER BY MAX(id) DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def get_session_events(self, session_id, *, run_id=None):
        """세션의 원본 이벤트를 저장된 순서대로 반환한다."""
        with self._database() as db:
            rows = db.execute(
                """
                SELECT payload FROM execution_events
                WHERE session_id = ? AND (? IS NULL OR run_id = ?) ORDER BY id
                """,
                (session_id, run_id, run_id),
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def delete_session_events(self, session_id):
        """지정한 세션에 현재 저장된 이벤트만 삭제하고 개수를 반환한다."""
        with self._database() as db:
            result = db.execute(
                "DELETE FROM execution_events WHERE session_id = ?",
                (session_id,),
            )
            return result.rowcount

    @contextmanager
    def capture(self, run_id):
        """지정한 실행의 이벤트를 구독하고 종료 시 구독을 해제한다."""
        storage_failed = False

        def on_event(event):
            nonlocal storage_failed
            if storage_failed:
                return
            if event["run_id"] == run_id and event["session_id"] is not None:
                try:
                    self._append(event)
                except sqlite3.Error as exc:
                    storage_failed = True
                    _logger.warning("실행 로그 저장 중단 (%s)", type(exc).__name__)

        unsubscribe = subscribe(on_event)
        try:
            yield
        finally:
            unsubscribe()

    def _append(self, event):
        payload = json.dumps(event, ensure_ascii=False)
        with self._database() as db:
            db.execute(
                """
                INSERT INTO execution_events
                    (session_id, run_id, event_type, timestamp, payload)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event["session_id"], event["run_id"], event["type"], event["timestamp"], payload),
            )
