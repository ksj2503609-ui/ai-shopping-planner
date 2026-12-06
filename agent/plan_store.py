"""생성된 코디 계획을 SQLite에서 관리한다."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, time
from pathlib import Path


DEFAULT_PLAN_PATH = Path(__file__).resolve().parents[1] / "outfit_plans.sqlite3"
_UNSET = object()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS outfit_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_date TEXT NOT NULL,
    start_time TEXT,
    end_time TEXT,
    place TEXT,
    created_at TEXT NOT NULL,
    snapshot TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS outfit_plans_visit_date ON outfit_plans (visit_date);
"""


def _visit_date(value):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("방문 날짜를 YYYY-MM-DD 형식으로 입력하세요.") from None
    if parsed.isoformat() != value:
        raise ValueError("방문 날짜를 YYYY-MM-DD 형식으로 입력하세요.")
    return value


def _visit_time(value):
    if value is None:
        return None
    try:
        parsed = time.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("방문 시각을 HH:MM 형식으로 입력하세요.") from None
    if parsed.tzinfo is not None or parsed.isoformat(timespec="minutes") != value:
        raise ValueError("방문 시각을 HH:MM 형식으로 입력하세요.")
    return value


def _overlaps(start, end, other_start, other_end):
    if start is None or other_start is None:
        return False
    if end is None and other_end is None:
        return start == other_start
    if end is None:
        return other_start <= start < other_end
    if other_end is None:
        return start <= other_start < end
    return start < other_end and other_start < end


def _schedule(visit_date, start, end):
    visit_date = _visit_date(visit_date)
    start = _visit_time(start)
    end = _visit_time(end)
    if end is not None and (start is None or end <= start):
        raise ValueError("종료 시각은 같은 날 시작 시각보다 늦어야 합니다.")
    return visit_date, start, end


def _plan_summary(row, snapshot):
    return {
        "id": row["id"],
        "date": row["visit_date"],
        "start_time": row["start_time"],
        "end_time": row["end_time"],
        "place": row["place"],
        "created_at": row["created_at"],
        "product_titles": {
            category: product["title"] for category, product in snapshot["products"].items()
        },
    }


def _plan_detail(row):
    snapshot = json.loads(row["snapshot"])
    return {**_plan_summary(row, snapshot), **snapshot}


def _find_overlaps(db, visit_date, start, end, exclude_id=None):
    same_day = db.execute(
        "SELECT * FROM outfit_plans WHERE visit_date = ? ORDER BY start_time, id",
        (visit_date,),
    ).fetchall()
    return [
        _plan_summary(row, json.loads(row["snapshot"]))
        for row in same_day
        if row["id"] != exclude_id and _overlaps(start, end, row["start_time"], row["end_time"])
    ]


class PlanStore:
    def __init__(self, db_path=DEFAULT_PLAN_PATH):
        self.db_path = Path(db_path)

    @contextmanager
    def _database(self):
        with closing(sqlite3.connect(self.db_path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.executescript(_SCHEMA)
            with db:
                yield db

    def save_plan(self, result, *, end_time=None):
        """그래프가 생성한 코디를 저장하고 같은 날의 시간 중복을 반환한다."""
        conditions = result.get("conditions") or {}
        visit_date, start, end = _schedule(conditions.get("date"), conditions.get("time"), end_time)

        products = {}
        tool_results = result.get("tool_results") or {}
        evaluation = result.get("evaluation") or {}
        conflicts = evaluation.get("checks", {}).get("exclusions", {}).get("matched", {})
        for category, item in tool_results.get("selected_products", {}).items():
            product = item.get("product") or {}
            if not product.get("title") or category in conflicts:
                continue
            detail = item.get("detail") or {}
            best_store = detail.get("cheapest_store") or {}
            products[category] = {
                "title": product["title"],
                "product_id": product.get("product_id"),
                "product_url": product.get("product_url"),
                "comparison_basis": detail.get("comparison_basis"),
                "seller": best_store.get("seller"),
                "price": best_store.get("price"),
                "total": best_store.get("total"),
                "seller_url": best_store.get("url"),
            }
        if not products:
            raise ValueError("저장할 추천 상품이 없습니다.")

        snapshot = {
            "products": products,
            "purpose": conditions.get("purpose"),
            "style": conditions.get("style"),
            "budget": conditions.get("budget"),
            "exclusions": conditions.get("exclusions") or [],
            "answer": result.get("final_answer"),
            "run_id": result.get("run_id"),
        }
        with self._database() as db:
            # 중복 검사와 저장 사이에 다른 작성자가 끼어들지 않도록 한다.
            db.execute("BEGIN IMMEDIATE")
            overlaps = _find_overlaps(db, visit_date, start, end)
            new_id = db.execute(
                """
                INSERT INTO outfit_plans (visit_date, start_time, end_time, place, created_at, snapshot)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    visit_date, start, end, conditions.get("place"),
                    datetime.now(UTC).isoformat(), json.dumps(snapshot, ensure_ascii=False),
                ),
            ).lastrowid
            row = db.execute("SELECT * FROM outfit_plans WHERE id = ?", (new_id,)).fetchone()
        return {"plan": _plan_detail(row), "overlaps": overlaps}

    def list_plans(self):
        with self._database() as db:
            rows = db.execute("SELECT * FROM outfit_plans ORDER BY visit_date, start_time, id").fetchall()
        return [_plan_summary(row, json.loads(row["snapshot"])) for row in rows]

    def get_plan(self, plan_id):
        with self._database() as db:
            row = db.execute("SELECT * FROM outfit_plans WHERE id = ?", (plan_id,)).fetchone()
        return _plan_detail(row) if row is not None else None

    def update_plan(self, plan_id, *, date=_UNSET, start_time=_UNSET, end_time=_UNSET, place=_UNSET):
        """전달받은 일정 항목을 수정하고 다른 계획과의 중복을 반환한다."""
        with self._database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM outfit_plans WHERE id = ?", (plan_id,)).fetchone()
            if row is None:
                return None

            visit_date, start, end = _schedule(
                row["visit_date"] if date is _UNSET else date,
                row["start_time"] if start_time is _UNSET else start_time,
                row["end_time"] if end_time is _UNSET else end_time,
            )
            location = row["place"] if place is _UNSET else place
            if location is not None and not isinstance(location, str):
                raise ValueError("방문 장소는 문자열로 입력하세요.")
            overlaps = _find_overlaps(db, visit_date, start, end, exclude_id=row["id"])
            updated = db.execute(
                """
                UPDATE outfit_plans SET visit_date = ?, start_time = ?, end_time = ?, place = ?
                WHERE id = ? RETURNING *
                """,
                (visit_date, start, end, location, plan_id),
            ).fetchone()
        return {"plan": _plan_detail(updated), "overlaps": overlaps}

    def delete_plan(self, plan_id):
        """지정한 계획을 삭제하고 삭제 여부를 반환한다."""
        with self._database() as db:
            result = db.execute("DELETE FROM outfit_plans WHERE id = ?", (plan_id,))
            return result.rowcount == 1
