"""Tests for SQLite persistence, profile contract, history, tasks, and thread safety."""

from __future__ import annotations

from pathlib import Path
import pytest

from backend import config, database
from backend.notice_processor import generate_notice_id


def _sample_notice(notice_id: str, title: str = "Scholarship Notice") -> dict:
    return {
        "id": notice_id,
        "title": title,
        "issuing_authority": "Dean Student Welfare",
        "summary": "Apply for merit scholarship.",
        "deadlines": [
            {
                "text": "Last date to apply",
                "source_page": 1,
                "excerpt": "Apply by 10/12/2026.",
                "status": "verified",
                "date": "2026-12-10",
            }
        ],
        "eligibility": [
            {
                "text": "Second-year B.Tech IT students",
                "source_page": 1,
                "excerpt": "Open to second-year B.Tech IT students.",
                "status": "verified",
                "applies_to_student": "yes",
            }
        ],
        "required_documents": [
            {
                "text": "Bonafide Certificate",
                "source_page": 1,
                "excerpt": "Attach Bonafide Certificate.",
                "status": "verified",
            }
        ],
        "instructions": [
            {
                "text": "Submit online on portal.",
                "source_page": 1,
                "excerpt": "Submit online on the student portal.",
                "status": "verified",
            }
        ],
        "tasks": [
            {
                "id": "task_1",
                "text": "Submit application online",
                "deadline": "2026-12-10",
                "source_page": 1,
                "excerpt": "Submit online on the student portal.",
                "status": "verified",
                "completed": False,
            },
            {
                "id": "task_2",
                "text": "Attach Bonafide Certificate",
                "deadline": None,
                "source_page": 1,
                "excerpt": "Attach Bonafide Certificate.",
                "status": "verified",
                "completed": False,
            },
        ],
    }


def test_save_and_load_profile_contract(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    assert database.load_profile(db_path=db) == {}

    ok = database.save_profile(
        {
            "college": "ABC Engineering College",
            "course": "B.Tech",
            "branch": "IT",
            "academic_year": "2nd Year",
            "extra_ignored": "should not persist",
        },
        db_path=db,
    )
    assert ok is True

    loaded = database.load_profile(db_path=db)
    assert loaded == {
        "college": "ABC Engineering College",
        "course": "B.Tech",
        "branch": "IT",
        "academic_year": "2nd Year",
    }


def test_save_retrieve_history_and_complete_notice(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    assert database.get_history(db_path=db) == []
    assert database.get_notice("unknown_id", db_path=db) == {}

    notice = _sample_notice("notice_abc")
    database.save_notice(notice, db_path=db)

    history = database.get_history(db_path=db)
    assert len(history) == 1
    assert history[0]["id"] == "notice_abc"
    assert history[0]["title"] == "Scholarship Notice"
    assert history[0]["issuing_authority"] == "Dean Student Welfare"
    assert history[0]["task_count"] == 2
    assert "analysed_at" in history[0]

    restored = database.get_notice("notice_abc", db_path=db)
    assert restored["id"] == "notice_abc"
    assert restored["summary"] == "Apply for merit scholarship."
    assert len(restored["tasks"]) == 2
    assert restored["eligibility"][0]["applies_to_student"] == "yes"


def test_task_completion_isolation_and_validation(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    n1 = _sample_notice("notice_1", "Notice One")
    n2 = _sample_notice("notice_2", "Notice Two")
    database.save_notice(n1, db_path=db)
    database.save_notice(n2, db_path=db)

    # Identical task_id ("task_1") across two notices must remain isolated
    assert database.save_task_status("notice_1", "task_1", True, db_path=db) is True
    assert database.save_task_status("notice_1", "missing_task", True, db_path=db) is False
    assert database.save_task_status("missing_notice", "task_1", True, db_path=db) is False
    assert database.save_task_status("notice_1", "task_1", "yes", db_path=db) is False  # type: ignore[arg-type]

    r1 = database.get_notice("notice_1", db_path=db)
    r2 = database.get_notice("notice_2", db_path=db)
    assert r1["tasks"][0]["completed"] is True
    assert r1["tasks"][1]["completed"] is False
    assert r2["tasks"][0]["completed"] is False


def test_deterministic_notice_id_and_reanalysis_preserves_tasks(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    pdf_bytes = b"%PDF-1.4 dummy bytes"
    prof1 = {"college": "XYZ", "course": "B.Tech", "branch": "IT", "academic_year": "2nd Year"}
    prof2 = {"college": "XYZ", "course": "B.Tech", "branch": "CSE", "academic_year": "2nd Year"}

    id1_a = generate_notice_id(pdf_bytes, prof1)
    id1_b = generate_notice_id(pdf_bytes, prof1)
    id2 = generate_notice_id(pdf_bytes, prof2)

    assert id1_a == id1_b
    assert id1_a != id2

    notice = _sample_notice(id1_a)
    database.save_notice(notice, db_path=db)
    assert database.save_task_status(id1_a, "task_1", True, db_path=db) is True

    # Re-analysing the same notice must not duplicate history and must preserve task_1=True
    reanalysed = _sample_notice(id1_a)
    saved = database.save_notice(reanalysed, db_path=db)
    assert saved["tasks"][0]["completed"] is True
    assert saved["tasks"][1]["completed"] is False
    assert len(database.get_history(db_path=db)) == 1
    assert database.get_notice(id1_a, db_path=db)["tasks"][0]["completed"] is True


def test_database_path_independent_of_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    isolated_root = tmp_path / "proj"
    expected_db = isolated_root / "data" / "nirdesh_ai.db"
    monkeypatch.setattr(config, "DB_PATH", expected_db)

    other_cwd = tmp_path / "somewhere_else"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    assert database.save_profile({"college": "Test", "course": "B.Tech", "branch": "IT", "academic_year": "2"}) is True
    assert expected_db.exists()
    assert database.load_profile()["college"] == "Test"
