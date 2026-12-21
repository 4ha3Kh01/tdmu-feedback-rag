import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from src.config import ROOT


DB_PATH = ROOT / 'data' / 'feedback.db'
_local = threading.local()


def _utcnow():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = getattr(_local, 'db', None)
    if db is None:
        db = sqlite3.connect(DB_PATH, check_same_thread=False)
        db.row_factory = sqlite3.Row
        _local.db = db
    return db


def init_db():
    db = connect()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS feedback (
            id TEXT PRIMARY KEY,
            text TEXT NOT NULL,
            topic TEXT NOT NULL,
            sentiment TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'user',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS change_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feedback_id TEXT NOT NULL,
            action TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            actor TEXT NOT NULL DEFAULT 'anonymous',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS user_survey (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usefulness INTEGER NOT NULL CHECK(usefulness BETWEEN 1 AND 5),
            ease_of_use INTEGER NOT NULL CHECK(ease_of_use BETWEEN 1 AND 5),
            trust INTEGER NOT NULL CHECK(trust BETWEEN 1 AND 5),
            comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
    """)
    db.commit()


def upsert_feedback(row, actor='system'):
    db = connect()
    now = _utcnow()
    existing = db.execute('SELECT * FROM feedback WHERE id = ?', (row['id'],)).fetchone()
    db.execute("""
        INSERT INTO feedback (id, text, topic, sentiment, source, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            text=excluded.text, topic=excluded.topic, sentiment=excluded.sentiment,
            source=excluded.source, updated_at=excluded.updated_at
    """, (row['id'], row['text'], row['topic'], row['sentiment'],
          row.get('source', 'user'), now, now))
    db.execute(
        'INSERT INTO change_history(feedback_id, action, old_value, new_value, actor, created_at) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (row['id'], 'create' if existing is None else 'update',
         None if existing is None else dict(existing).__str__(),
         dict(row).__str__(), actor, now),
    )
    db.commit()


def sync_feedback(rows):
    """Đồng bộ bản chụp kho vector mà không tạo nhật ký như thao tác người dùng."""
    db = connect()
    now = _utcnow()
    db.executemany("""
        INSERT INTO feedback (id, text, topic, sentiment, source, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            text=excluded.text, topic=excluded.topic, sentiment=excluded.sentiment,
            source=excluded.source, updated_at=excluded.updated_at
    """, [
        (r['id'], r['text'], r['topic'], r['sentiment'],
         r.get('source', 'unknown'), now, now)
        for r in rows
    ])
    db.commit()


def find_by_text(text):
    normalized = ' '.join(text.lower().split())
    db = connect()
    for row in db.execute('SELECT id, text FROM feedback'):
        if ' '.join(row['text'].lower().split()) == normalized:
            return row['id']
    return None


def get_feedback(item_id):
    row = connect().execute('SELECT * FROM feedback WHERE id = ?', (item_id,)).fetchone()
    return dict(row) if row else None


def delete_feedback(item_id, actor='admin'):
    db = connect()
    row = db.execute('SELECT * FROM feedback WHERE id = ?', (item_id,)).fetchone()
    if not row:
        return False
    db.execute('DELETE FROM feedback WHERE id = ?', (item_id,))
    db.execute(
        'INSERT INTO change_history(feedback_id, action, old_value, new_value, actor, created_at) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (item_id, 'delete', dict(row).__str__(), None, actor, _utcnow()),
    )
    db.commit()
    return True


def history(limit=100):
    rows = connect().execute(
        'SELECT * FROM change_history ORDER BY id DESC LIMIT ?', (limit,)
    ).fetchall()
    return [dict(row) for row in rows]


def add_survey(usefulness, ease_of_use, trust, comment=''):
    db = connect()
    cur = db.execute(
        'INSERT INTO user_survey(usefulness, ease_of_use, trust, comment, created_at) '
        'VALUES (?, ?, ?, ?, ?)',
        (usefulness, ease_of_use, trust, comment.strip(), _utcnow()),
    )
    db.commit()
    return cur.lastrowid


def survey_rows():
    rows = connect().execute(
        'SELECT * FROM user_survey ORDER BY id DESC'
    ).fetchall()
    return [dict(row) for row in rows]

