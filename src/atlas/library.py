"""Local, content-addressed documents and session history."""

import json
import hashlib
import sqlite3
from pathlib import Path
from contextlib import closing, contextmanager

from .schema import Paper
from .ruled import NUMBER
from .pdf import PDFError, parse_pdf


class Library:
    def __init__(self, path: Path):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = path / "atlas.sqlite3"

        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS papers (
                    id TEXT PRIMARY KEY, summary TEXT NOT NULL, content TEXT NOT NULL, pdf BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, selected TEXT REFERENCES papers(id), updated REAL DEFAULT (unixepoch('subsec'))
                );
                CREATE TABLE IF NOT EXISTS reference_papers (
                    session TEXT PRIMARY KEY REFERENCES sessions(id), paper_id TEXT NOT NULL REFERENCES papers(id)
                );
                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id), data TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS turns_by_session ON turns(session, id);
            """)

            if db.execute("PRAGMA user_version").fetchone()[0] < 1:
                self.refresh_tables(db)
                db.execute("PRAGMA user_version=1")

    @staticmethod
    def refresh_tables(db):
        """Revisit previously empty indexes once. Keep the original PDF, paper ID and session links."""
        papers = db.execute("SELECT id FROM papers WHERE json_extract(summary, '$.tables') = 0").fetchall()

        for (paper_id,) in papers:
            content = db.execute("SELECT content FROM papers WHERE id=?", (paper_id,)).fetchone()[0]
            paper = Paper.model_validate_json(content)
            if not any(NUMBER.fullmatch(line) for page in paper.pages for line in page.splitlines()):
                continue

            data = db.execute("SELECT pdf FROM papers WHERE id=?", (paper_id,)).fetchone()[0]
            try:
                updated = parse_pdf(data, source=paper.source, title=paper.title)
            except PDFError:
                continue

            if updated.id == paper_id and updated.tables:
                db.execute(
                    "UPDATE papers SET summary=?, content=? WHERE id=?",
                    (json.dumps(updated.summary()), updated.model_dump_json(), paper_id),
                )

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def add(self, data: bytes, source: str = "", title: str = "") -> Paper:
        digest = hashlib.sha256(data).hexdigest()[:20]
        previous = self.get(digest)

        if previous:
            return previous

        paper = parse_pdf(data, source=source, title=title)

        with self.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO papers(id, summary, content, pdf) VALUES (?, ?, ?, ?)",
                (paper.id, json.dumps(paper.summary()), paper.model_dump_json(), data),
            )

        return paper

    def summaries(self) -> list[dict]:
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT summary FROM papers ORDER BY rowid DESC")]

    def get(self, paper_id: str) -> Paper | None:
        with self.connect() as db:
            row = db.execute("SELECT content FROM papers WHERE id=?", (paper_id,)).fetchone()

        return Paper.model_validate_json(row[0]) if row else None

    def pdf(self, paper_id: str) -> bytes | None:
        with self.connect() as db:
            row = db.execute("SELECT pdf FROM papers WHERE id=?", (paper_id,)).fetchone()

        return row[0] if row else None

    def select(self, session: str, paper_id: str | None, reference_id: str | None = None):
        if reference_id and (not paper_id or paper_id == reference_id):
            raise ValueError("Choose two distinct papers.")

        with self.connect() as db:
            db.execute(
                """
                INSERT INTO sessions(id, selected) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET selected=excluded.selected, updated=unixepoch('subsec')
            """,
                (session, paper_id),
            )

            db.execute("DELETE FROM reference_papers WHERE session=?", (session,))
            if reference_id:
                db.execute("INSERT INTO reference_papers VALUES (?, ?)", (session, reference_id))

    def reference(self, session: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT paper_id FROM reference_papers WHERE session=?", (session,)).fetchone()

        return row[0] if row else None

    def selected(self, session: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT selected FROM sessions WHERE id=?", (session,)).fetchone()

        return row[0] if row else None

    def state(self, session: str) -> tuple[str | None, str | None, str]:
        with self.connect() as db:
            row = db.execute(
                """
                SELECT selected, paper_id, (SELECT max(id) FROM turns WHERE session=?)
                FROM sessions LEFT JOIN reference_papers ON sessions.id=reference_papers.session WHERE sessions.id=?
                """,
                (session, session),
            ).fetchone()

        return (row[0], row[1], f"{row[0] or ''}:{row[1] or ''}:{row[2] or 0}") if row else (None, None, "::0")

    def save_turn(self, session: str, turn: dict):
        with self.connect() as db:
            db.execute(
                """
                INSERT INTO sessions(id) VALUES (?)
                ON CONFLICT(id) DO UPDATE SET updated=unixepoch('subsec')
            """,
                (session,),
            )
            db.execute("INSERT INTO turns(session, data) VALUES (?, ?)", (session, json.dumps(turn, ensure_ascii=False)))

    def history(self, session: str) -> list[dict]:
        """Load conversation text and references without materializing score arrays or trace data."""
        with self.connect() as db:
            rows = db.execute(
                """
                SELECT json_remove(data, '$.steps', '$.trace_id', '$.trace_url', '$.usage', '$.quotes',
                                   '$.result.cells', '$.selection.rows')
                FROM turns WHERE session=? ORDER BY id
                """,
                (session,),
            )
            return [json.loads(row[0]) for row in rows]

    def turns(self, session: str, limit: int = -1) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT data FROM turns WHERE session=? ORDER BY id DESC LIMIT ?", (session, limit)).fetchall()

        return [json.loads(row[0]) for row in reversed(rows)]
