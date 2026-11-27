"""Thread-safe SQLite persistence layer for NIRDESH AI."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend import config
from backend.schemas import AnalysisError, normalize_profile


def _resolve_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve database path, defaulting to project-root data/nirdesh_ai.db."""
    path = Path(db_path) if db_path is not None else config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def _get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Open a fresh SQLite connection per operation for Streamlit thread safety."""
    resolved = _resolve_db_path(db_path)
    conn = sqlite3.connect(
        str(resolved),
        timeout=30.0,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")  # readers never block the writer
        conn.execute("PRAGMA synchronous = NORMAL;")
        yield conn
    finally:
        conn.close()


_INITIALISED: set[str] = set()


def init_db(db_path: Path | str | None = None) -> None:
    """Initialise SQLite schema if tables do not already exist (once per process)."""
    key = str(_resolve_db_path(db_path))
    if key in _INITIALISED and Path(key).exists():
        return
    with _get_connection(db_path) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notices (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    issuing_authority TEXT NOT NULL DEFAULT '',
                    analysed_at TEXT NOT NULL,
                    full_analysis_json TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS student_profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    profile_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    notice_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
                    PRIMARY KEY (notice_id, task_id),
                    FOREIGN KEY (notice_id) REFERENCES notices(id) ON DELETE CASCADE
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notice_files (
                    notice_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL DEFAULT '',
                    pdf BLOB NOT NULL,
                    FOREIGN KEY (notice_id) REFERENCES notices(id) ON DELETE CASCADE
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS qa_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    notice_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (notice_id) REFERENCES notices(id) ON DELETE CASCADE
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_notices_time ON notices(analysed_at DESC);")
    _INITIALISED.add(key)


def save_profile(profile: dict[str, Any], db_path: Path | str | None = None) -> bool:
    """Save the 4-field student profile dictionary in SQLite."""
    if not isinstance(profile, dict):
        return False

    try:
        normalized = normalize_profile(profile)
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(normalized, ensure_ascii=False)

        init_db(db_path)
        with _get_connection(db_path) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO student_profile (id, profile_json, updated_at)
                    VALUES (1, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        profile_json = excluded.profile_json,
                        updated_at = excluded.updated_at;
                    """,
                    (payload, now_iso),
                )
        return True
    except (sqlite3.Error, ValueError, TypeError):
        return False


def load_profile(db_path: Path | str | None = None) -> dict[str, str]:
    """Load the saved student profile, or return {} if none exists."""
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            row = conn.execute(
                "SELECT profile_json FROM student_profile WHERE id = 1;"
            ).fetchone()
        if row is None:
            return {}
        data = json.loads(row["profile_json"])
        return normalize_profile(data)
    except (sqlite3.Error, ValueError, TypeError, json.JSONDecodeError):
        return {}


def save_notice(notice: dict[str, Any], db_path: Path | str | None = None) -> dict[str, Any]:
    """Persist a validated notice analysis and its tasks in a single transaction.

    Preserves existing task completion statuses for matching task IDs when the
    same notice ID is analysed again.
    """
    if not isinstance(notice, dict) or not notice.get("id"):
        raise AnalysisError("Cannot save an invalid notice analysis.")

    notice_id = str(notice["id"])
    title = str(notice.get("title") or "Untitled Notice")
    issuing_authority = str(notice.get("issuing_authority") or "")
    now_iso = datetime.now(timezone.utc).isoformat()

    # Work on a shallow copy with copied tasks list so caller's dict isn't mutated unexpectedly
    notice_to_store = dict(notice)
    raw_tasks = notice.get("tasks") or []

    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            with conn:
                existing_rows = conn.execute(
                    "SELECT task_id, completed FROM tasks WHERE notice_id = ?;",
                    (notice_id,),
                ).fetchall()
                existing_states: dict[str, bool] = {
                    str(r["task_id"]): bool(r["completed"]) for r in existing_rows
                }

                merged_tasks: list[dict[str, Any]] = []
                for task in raw_tasks:
                    task_copy = dict(task)
                    tid = str(task_copy["id"])
                    if tid in existing_states:
                        task_copy["completed"] = existing_states[tid]
                    else:
                        task_copy["completed"] = bool(task_copy.get("completed", False))
                    merged_tasks.append(task_copy)

                notice_to_store["tasks"] = merged_tasks
                full_json = json.dumps(notice_to_store, ensure_ascii=False)

                conn.execute(
                    """
                    INSERT INTO notices (id, title, issuing_authority, analysed_at, full_analysis_json)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        title = excluded.title,
                        issuing_authority = excluded.issuing_authority,
                        analysed_at = excluded.analysed_at,
                        full_analysis_json = excluded.full_analysis_json;
                    """,
                    (notice_id, title, issuing_authority, now_iso, full_json),
                )

                conn.execute("DELETE FROM tasks WHERE notice_id = ?;", (notice_id,))
                for task in merged_tasks:
                    conn.execute(
                        """
                        INSERT INTO tasks (notice_id, task_id, completed)
                        VALUES (?, ?, ?);
                        """,
                        (notice_id, str(task["id"]), 1 if task["completed"] else 0),
                    )
        return notice_to_store
    except sqlite3.Error as exc:
        raise AnalysisError("Failed to save notice analysis to the local database.") from exc


def get_history(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return a list of analysed notice summaries ordered most recent first."""
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    n.id,
                    n.title,
                    n.issuing_authority,
                    n.analysed_at,
                    n.full_analysis_json,
                    COUNT(t.task_id) AS task_count,
                    COALESCE(SUM(t.completed), 0) AS done_count
                FROM notices n
                LEFT JOIN tasks t ON n.id = t.notice_id
                GROUP BY n.id
                ORDER BY n.analysed_at DESC, n.rowid DESC;
                """
            ).fetchall()

        history: list[dict[str, Any]] = []
        for row in rows:
            try:
                full = json.loads(row["full_analysis_json"])
            except (json.JSONDecodeError, TypeError):
                full = {}
            dates = sorted(d["date"] for d in full.get("deadlines", []) if d.get("date"))
            history.append(
                {
                    "id": str(row["id"]),
                    "title": str(row["title"]),
                    "issuing_authority": str(row["issuing_authority"]),
                    "analysed_at": str(row["analysed_at"]),
                    "task_count": int(row["task_count"]),
                    # Extra (additive) fields for richer history views
                    "done_count": int(row["done_count"]),
                    "notice_type": full.get("notice_type", "general"),
                    "overall_applicability": full.get("overall_applicability", "unknown"),
                    "next_deadline": next((d for d in dates if d >= _today()), dates[-1] if dates else None),
                }
            )
        return history
    except sqlite3.Error:
        return []


def get_notice(notice_id: str, db_path: Path | str | None = None) -> dict[str, Any]:
    """Retrieve a complete previously analysed notice with latest task statuses.

    Returns {} if the notice does not exist.
    """
    if not isinstance(notice_id, str) or not notice_id.strip():
        return {}

    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            notice_row = conn.execute(
                "SELECT full_analysis_json FROM notices WHERE id = ?;",
                (notice_id.strip(),),
            ).fetchone()
            if notice_row is None:
                return {}

            task_rows = conn.execute(
                "SELECT task_id, completed FROM tasks WHERE notice_id = ?;",
                (notice_id.strip(),),
            ).fetchall()

        notice_data: dict[str, Any] = json.loads(notice_row["full_analysis_json"])
        task_status_map: dict[str, bool] = {
            str(row["task_id"]): bool(row["completed"]) for row in task_rows
        }

        tasks = notice_data.get("tasks") or []
        for task in tasks:
            tid = str(task.get("id", ""))
            if tid in task_status_map:
                task["completed"] = task_status_map[tid]
            else:
                task["completed"] = bool(task.get("completed", False))

        return notice_data
    except (sqlite3.Error, json.JSONDecodeError, TypeError):
        return {}


def save_task_status(
    notice_id: str,
    task_id: str,
    completed: bool,
    db_path: Path | str | None = None,
) -> bool:
    """Update the completion state of a task belonging to a specific notice."""
    if not isinstance(notice_id, str) or not notice_id.strip():
        return False
    if not isinstance(task_id, str) or not task_id.strip():
        return False
    if not isinstance(completed, bool):
        return False

    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE tasks
                    SET completed = ?
                    WHERE notice_id = ? AND task_id = ?;
                    """,
                    (1 if completed else 0, notice_id.strip(), task_id.strip()),
                )
        return cursor.rowcount == 1
    except sqlite3.Error:
        return False


# ---------------------------------------------------------------------------
# New helpers (additive API)
# ---------------------------------------------------------------------------
def _today() -> str:
    from datetime import date

    return date.today().isoformat()


def get_cached_notice(notice_id: str, db_path: Path | str | None = None) -> dict[str, Any]:
    """Alias of get_notice used by the processor's result cache."""
    return get_notice(notice_id, db_path=db_path)


def save_pdf(notice_id: str, pdf_bytes: bytes, filename: str = "", db_path: Path | str | None = None) -> bool:
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO notice_files (notice_id, filename, pdf) VALUES (?, ?, ?)
                    ON CONFLICT(notice_id) DO UPDATE SET filename = excluded.filename, pdf = excluded.pdf;
                    """,
                    (notice_id, filename or "", sqlite3.Binary(bytes(pdf_bytes))),
                )
        return True
    except sqlite3.Error:
        return False


def get_pdf(notice_id: str, db_path: Path | str | None = None) -> bytes | None:
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            row = conn.execute("SELECT pdf FROM notice_files WHERE notice_id = ?;", (notice_id,)).fetchone()
        return bytes(row["pdf"]) if row else None
    except sqlite3.Error:
        return None


def delete_notice(notice_id: str, db_path: Path | str | None = None) -> bool:
    if not isinstance(notice_id, str) or not notice_id.strip():
        return False
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            with conn:
                cur = conn.execute("DELETE FROM notices WHERE id = ?;", (notice_id.strip(),))
        return cur.rowcount == 1
    except sqlite3.Error:
        return False


def get_all_deadlines(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Every dated deadline across all notices, soonest first, with task progress."""
    out: list[dict[str, Any]] = []
    for summary in get_history(db_path=db_path):
        notice = get_notice(summary["id"], db_path=db_path)
        tasks = notice.get("tasks", [])
        for d in notice.get("deadlines", []):
            if not d.get("date"):
                continue
            linked = [t for t in tasks if t.get("deadline") == d["date"]]
            out.append(
                {
                    "notice_id": summary["id"],
                    "notice_title": summary["title"],
                    "notice_type": notice.get("notice_type", "general"),
                    "date": d["date"],
                    "text": d.get("text", ""),
                    "status": d.get("status", "needs_check"),
                    "source_page": d.get("source_page"),
                    "tasks_total": len(linked),
                    "tasks_done": sum(1 for t in linked if t.get("completed")),
                }
            )
    return sorted(out, key=lambda x: x["date"])


def log_qa(notice_id: str, role: str, content: dict[str, Any], db_path: Path | str | None = None) -> None:
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            with conn:
                conn.execute(
                    "INSERT INTO qa_log (notice_id, role, content_json, created_at) VALUES (?, ?, ?, ?);",
                    (notice_id, role, json.dumps(content, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
                )
    except sqlite3.Error:
        pass


def get_qa(notice_id: str, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                "SELECT role, content_json FROM qa_log WHERE notice_id = ? ORDER BY id;", (notice_id,)
            ).fetchall()
        return [{"role": r["role"], **json.loads(r["content_json"])} for r in rows]
    except (sqlite3.Error, json.JSONDecodeError):
        return []


def clear_qa(notice_id: str, db_path: Path | str | None = None) -> None:
    try:
        init_db(db_path)
        with _get_connection(db_path) as conn:
            with conn:
                conn.execute("DELETE FROM qa_log WHERE notice_id = ?;", (notice_id,))
    except sqlite3.Error:
        pass
