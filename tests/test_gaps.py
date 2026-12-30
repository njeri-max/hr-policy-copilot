import sqlite3
import time

from app.gaps import GapLog
from app.safety import redact


def test_rows_expire(tmp_path):
    log = GapLog(tmp_path / "gaps.db", retention_days=1)
    log.record("Do we have a pension?")
    with sqlite3.connect(tmp_path / "gaps.db") as db:
        db.execute("UPDATE gaps SET asked_at = asked_at - 90000")
    db.close()
    assert log.report() == []


def test_redaction_keeps_ordinary_numbers():
    assert redact("Can I claim KES 4,500 for 3 nights?") == "Can I claim KES 4,500 for 3 nights?"
    assert redact("Call +254 712 345 678") == "Call [number]"
    assert redact("see https://x.test/me?id=1") == "see [link]"


def test_redaction_is_fast_on_hostile_input():
    started = time.perf_counter()
    assert redact("!" * 200_000) == "!" * 200_000
    assert time.perf_counter() - started < 1
