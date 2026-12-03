import json
import os
import sqlite3
import tempfile
from datetime import datetime, timedelta

import pytest

from tools.memory import (
    export_stats_json,
    get_memory_stats,
    init_db,
    is_duplicate,
    record_evaluation,
)


@pytest.fixture
def temp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    init_db(path)
    yield path
    if os.path.exists(path):
        os.remove(path)


def test_database_initialization(temp_db):
    conn = sqlite3.connect(temp_db)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(issues)")
    columns = {row[1] for row in cursor.fetchall()}
    conn.close()

    expected_cols = {
        "id",
        "url",
        "title",
        "repo",
        "status",
        "processed_at",
        "score",
        "explanation",
        "implementation_hint",
        "ttl_days",
    }
    assert expected_cols.issubset(columns)


def test_emailed_issue_permanent_deduplication(temp_db):
    issue = {
        "id": "101",
        "url": "https://github.com/test/repo/issues/1",
        "title": "Emailed Test Issue",
        "repo": "test/repo",
    }

    assert not is_duplicate(issue["url"], target_db_path=temp_db)

    record_evaluation(
        issue, status="emailed", score=9, explanation="Great fit", target_db_path=temp_db
    )

    assert is_duplicate(issue["url"], target_db_path=temp_db)


def test_negative_cache_ttl(temp_db):
    issue = {
        "id": "102",
        "url": "https://github.com/test/repo/issues/2",
        "title": "Low Score Issue",
        "repo": "test/repo",
    }

    # Store with status 'skipped_low_score' and 14-day TTL
    record_evaluation(
        issue, status="skipped_low_score", score=3, ttl_days=14, target_db_path=temp_db
    )

    # Should be considered duplicate right now (within TTL)
    assert is_duplicate(issue["url"], target_db_path=temp_db)

    # Manually backdate the processed_at to 20 days ago
    conn = sqlite3.connect(temp_db)
    past_date = (datetime.now() - timedelta(days=20)).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("UPDATE issues SET processed_at = ? WHERE url = ?", (past_date, issue["url"]))
    conn.commit()
    conn.close()

    # Now that TTL expired, is_duplicate should be False (eligible for re-evaluation)
    assert not is_duplicate(issue["url"], target_db_path=temp_db)


def test_memory_statistics(temp_db):
    record_evaluation({"url": "http://1", "title": "A"}, status="emailed", target_db_path=temp_db)
    record_evaluation(
        {"url": "http://2", "title": "B"}, status="skipped_low_score", target_db_path=temp_db
    )
    record_evaluation({"url": "http://3", "title": "C"}, status="claimed", target_db_path=temp_db)

    stats = get_memory_stats(target_db_path=temp_db)
    assert stats["total_tracked"] == 3
    assert stats["emailed"] == 1
    assert stats["skipped_low_score"] == 1
    assert stats["claimed"] == 1


def test_export_stats_json(temp_db, tmp_path):
    record_evaluation({"url": "http://1", "title": "A"}, status="emailed", target_db_path=temp_db)
    record_evaluation({"url": "http://2", "title": "B"}, status="claimed", target_db_path=temp_db)

    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    (reports_dir / "report_20260909_120000.md").write_text("# Report 1", encoding="utf-8")
    (reports_dir / "report_20260910_120000.md").write_text("# Report 2", encoding="utf-8")

    out_file = tmp_path / "data" / "stats.json"
    payload = export_stats_json(
        output_path=str(out_file),
        target_db_path=temp_db,
        reports_dir=str(reports_dir),
    )

    assert out_file.exists()
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert loaded == payload
    assert loaded["reports_count"] == 2
    assert loaded["issues"]["total_tracked"] == 2
    assert loaded["issues"]["emailed"] == 1
    assert loaded["issues"]["claimed"] == 1
    assert "tier" in loaded["progression"]
    assert "generated_at" in loaded
