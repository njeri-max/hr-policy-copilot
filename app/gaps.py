"""Record questions the policies could not answer, so HR can see what is missing.

Sensitive questions never reach this log, no user identity is stored, contact details are
removed, and rows expire.
"""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypedDict

from app.rag import tokens
from app.safety import redact


class Gap(TypedDict):
    question: str
    count: int
    last_asked: str


class GapLog:
    def __init__(self, path: Path, retention_days: int = 90) -> None:
        self._path = path
        self._retention = retention_days * 86_400
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS gaps (asked_at REAL, question TEXT)")

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _expire(self, db: sqlite3.Connection) -> None:
        db.execute("DELETE FROM gaps WHERE asked_at < ?", (time.time() - self._retention,))

    def record(self, question: str) -> None:
        with self._db() as db:
            self._expire(db)
            db.execute("INSERT INTO gaps VALUES (?, ?)", (time.time(), redact(question)))

    def report(self) -> list[Gap]:
        """Similar questions grouped together, most asked first."""
        with self._db() as db:
            self._expire(db)
            rows = db.execute("SELECT asked_at, question FROM gaps ORDER BY asked_at").fetchall()
        groups: list[tuple[set[str], str, list[float]]] = []
        for asked_at, question in rows:
            words = set(tokens(question))
            for known, _, times in groups:
                if len(words & known) >= 0.5 * max(1, len(words | known)):
                    times.append(asked_at)
                    break
            else:
                groups.append((words, question, [asked_at]))
        groups.sort(key=lambda g: (-len(g[2]), -g[2][-1]))
        return [
            Gap(
                question=question,
                count=len(times),
                last_asked=time.strftime("%Y-%m-%d", time.gmtime(times[-1])),
            )
            for _, question, times in groups
        ]
