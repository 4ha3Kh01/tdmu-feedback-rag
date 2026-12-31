import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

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


def _ensure_column(db, table, column, ddl):
    cols = {row['name'] for row in db.execute(f'PRAGMA table_info({table})').fetchall()}
    if column not in cols:
        db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}')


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
        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id TEXT NOT NULL UNIQUE,
            course_name TEXT NOT NULL,
            department TEXT NOT NULL DEFAULT '',
            semester TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            course_id TEXT NOT NULL DEFAULT '',
            mode TEXT NOT NULL DEFAULT 'rag',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS conversation_messages (
            id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            citations_json TEXT NOT NULL DEFAULT '[]',
            refused INTEGER NOT NULL DEFAULT 0,
            rating TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS saved_recommendations (
            id TEXT PRIMARY KEY,
            course_id TEXT NOT NULL DEFAULT '',
            course_name TEXT NOT NULL DEFAULT '',
            topic TEXT NOT NULL DEFAULT '',
            study_style TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL,
            citations_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
    """)

    # Migration an toàn cho DB hiện có để hỗ trợ đầy đủ lược đồ EduThinks.
    _ensure_column(db, 'feedback', 'course_id', "TEXT NOT NULL DEFAULT ''")
    _ensure_column(db, 'feedback', 'course_name', "TEXT NOT NULL DEFAULT ''")
    _ensure_column(db, 'feedback', 'semester', "TEXT NOT NULL DEFAULT ''")
    _ensure_column(db, 'feedback', 'aspect', "TEXT NOT NULL DEFAULT ''")
    _ensure_column(db, 'feedback', 'anonymized', "TEXT NOT NULL DEFAULT 'yes'")
    _ensure_column(db, 'feedback', 'verification_status', "TEXT NOT NULL DEFAULT 'unverified'")
    _ensure_column(db, 'feedback', 'data_origin', "TEXT NOT NULL DEFAULT 'real'")

    _ensure_column(db, 'user_survey', 'evidence_clarity', 'INTEGER')
    _ensure_column(db, 'user_survey', 'recommendation_relevance', 'INTEGER')
    _ensure_column(db, 'user_survey', 'course_id', "TEXT NOT NULL DEFAULT ''")
    _ensure_column(db, 'user_survey', 'status', "TEXT NOT NULL DEFAULT 'new'")

    db.commit()


def _feedback_tuple(row, now):
    return (
        row['id'],
        row['text'],
        row['topic'],
        row['sentiment'],
        row.get('source', 'user') or 'user',
        row.get('course_id', '') or '',
        row.get('course_name', '') or '',
        row.get('semester', '') or '',
        row.get('aspect', '') or '',
        row.get('anonymized', 'yes') or 'yes',
        row.get('verification_status', 'unverified') or 'unverified',
        row.get('data_origin', 'real') or 'real',
        row.get('created_at') or now,
        now,
    )


def upsert_feedback(row, actor='system', batch=False):
    db = connect()
    if not batch:
        init_db()
    now = _utcnow()
    existing = db.execute('SELECT * FROM feedback WHERE id = ?', (row['id'],)).fetchone()
    db.execute("""
        INSERT INTO feedback (
            id, text, topic, sentiment, source,
            course_id, course_name, semester, aspect,
            anonymized, verification_status, data_origin,
            created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            text=excluded.text,
            topic=excluded.topic,
            sentiment=excluded.sentiment,
            source=excluded.source,
            course_id=excluded.course_id,
            course_name=excluded.course_name,
            semester=excluded.semester,
            aspect=excluded.aspect,
            anonymized=excluded.anonymized,
            verification_status=excluded.verification_status,
            data_origin=excluded.data_origin,
            updated_at=excluded.updated_at
    """, _feedback_tuple(row, now))
    db.execute(
        'INSERT INTO change_history(feedback_id, action, old_value, new_value, actor, created_at) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (row['id'], 'create' if existing is None else 'update',
         None if existing is None else json.dumps(dict(existing), ensure_ascii=False),
         json.dumps(dict(row), ensure_ascii=False), actor, now),
    )
    if not batch:
        db.commit()


def sync_feedback(rows, replace=False):
    """Đồng bộ bản chụp kho vector mà không ghi đè mất các trường mở rộng hay tạo nhật ký."""
    db = connect()
    init_db()
    now = _utcnow()
    desired_ids = {r['id'] for r in rows}
    if replace:
        if desired_ids:
            placeholders = ','.join('?' for _ in desired_ids)
            db.execute(
                f'DELETE FROM feedback WHERE id NOT IN ({placeholders})',
                tuple(desired_ids),
            )
        else:
            db.execute('DELETE FROM feedback')
    for r in rows:
        existing = db.execute('SELECT * FROM feedback WHERE id = ?', (r['id'],)).fetchone()
        if existing:
            ex = dict(existing)
            db.execute("""
                UPDATE feedback SET
                    text=?, topic=?, sentiment=?, source=?,
                    course_id=?, course_name=?, semester=?, aspect=?,
                    anonymized=?, verification_status=?, data_origin=?,
                    updated_at=?
                WHERE id=?
            """, (
                r['text'],
                r['topic'],
                r['sentiment'],
                r.get('source') or ex.get('source') or 'unknown',
                r.get('course_id') if r.get('course_id') is not None else ex.get('course_id', ''),
                r.get('course_name') if r.get('course_name') is not None else ex.get('course_name', ''),
                r.get('semester') if r.get('semester') is not None else ex.get('semester', ''),
                r.get('aspect') if r.get('aspect') is not None else ex.get('aspect', ''),
                r.get('anonymized') or ex.get('anonymized', 'yes'),
                r.get('verification_status') or ex.get('verification_status', 'unverified'),
                r.get('data_origin') or ex.get('data_origin', 'real'),
                now,
                r['id'],
            ))
        else:
            db.execute("""
                INSERT INTO feedback (
                    id, text, topic, sentiment, source,
                    course_id, course_name, semester, aspect,
                    anonymized, verification_status, data_origin,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, _feedback_tuple(r, now))
    db.commit()


def find_by_text(text):
    normalized = ' '.join(str(text).lower().split())
    db = connect()
    init_db()
    for row in db.execute('SELECT id, text FROM feedback'):
        if ' '.join(row['text'].lower().split()) == normalized:
            return row['id']
    return None


def get_feedback(item_id):
    init_db()
    row = connect().execute('SELECT * FROM feedback WHERE id = ?', (item_id,)).fetchone()
    return dict(row) if row else None


def all_feedbacks():
    init_db()
    rows = connect().execute('SELECT * FROM feedback ORDER BY created_at DESC, id ASC').fetchall()
    return [dict(row) for row in rows]

def user_changes():
    """Trả về (bản ghi do người dùng thêm/sửa/nhập, tập ID đã bị xóa)."""
    init_db()
    db = connect()
    edited = db.execute(
        "SELECT * FROM feedback WHERE id IN (SELECT feedback_id FROM change_history "
        "WHERE actor IN ('user', 'import', 'admin'))"
    ).fetchall()
    deleted = db.execute(
        "SELECT feedback_id FROM change_history WHERE action = 'delete' "
        "AND feedback_id NOT IN (SELECT id FROM feedback)"
    ).fetchall()
    return [dict(r) for r in edited], {r['feedback_id'] for r in deleted}

def delete_feedback(item_id, actor='admin'):
    db = connect()
    init_db()
    row = db.execute('SELECT * FROM feedback WHERE id = ?', (item_id,)).fetchone()
    if not row:
        return False
    db.execute('DELETE FROM feedback WHERE id = ?', (item_id,))
    db.execute(
        'INSERT INTO change_history(feedback_id, action, old_value, new_value, actor, created_at) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (item_id, 'delete', json.dumps(dict(row), ensure_ascii=False), None, actor, _utcnow()),
    )
    db.commit()
    return True


def history(limit=100):
    init_db()
    rows = connect().execute(
        'SELECT * FROM change_history ORDER BY id DESC LIMIT ?', (limit,)
    ).fetchall()
    return [dict(row) for row in rows]


def add_survey(usefulness, ease_of_use, trust, comment='',
               evidence_clarity=None, recommendation_relevance=None, course_id=''):
    db = connect()
    init_db()
    cur = db.execute(
        'INSERT INTO user_survey('
        'usefulness, ease_of_use, trust, comment, '
        'evidence_clarity, recommendation_relevance, course_id, status, created_at'
        ') VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (usefulness, ease_of_use, trust, str(comment or '').strip(),
         evidence_clarity, recommendation_relevance, str(course_id or '').strip(),
         'new', _utcnow()),
    )
    db.commit()
    return cur.lastrowid


def update_survey_status(survey_id, status):
    db = connect()
    init_db()
    cur = db.execute('UPDATE user_survey SET status = ? WHERE id = ?', (status, survey_id))
    db.commit()
    return cur.rowcount > 0


def survey_rows():
    init_db()
    rows = connect().execute(
        'SELECT * FROM user_survey ORDER BY id DESC'
    ).fetchall()
    return [dict(row) for row in rows]


def survey_summary():
    rows = survey_rows()
    if not rows:
        return {'total': 0, 'averages': {}}
    keys = {
        'usefulness_score': 'usefulness',
        'usability_score': 'ease_of_use',
        'trust_score': 'trust',
        'evidence_clarity_score': 'evidence_clarity',
        'recommendation_relevance_score': 'recommendation_relevance',
    }
    averages = {}
    for out_key, col in keys.items():
        vals = [r[col] for r in rows if r.get(col) is not None]
        averages[out_key] = round(sum(vals) / len(vals), 2) if vals else None
    return {'total': len(rows), 'averages': averages}


# === Courses ===

def list_courses():
    init_db()
    rows = connect().execute('SELECT * FROM courses ORDER BY course_id ASC').fetchall()
    return [dict(r) for r in rows]


def get_course(course_id):
    init_db()
    row = connect().execute(
        'SELECT * FROM courses WHERE course_id = ?', (course_id,)
    ).fetchone()
    return dict(row) if row else None


def upsert_course(course_id, course_name, department='', semester='', description='', status='active'):
    db = connect()
    init_db()
    now = _utcnow()
    db.execute("""
        INSERT INTO courses (course_id, course_name, department, semester, description, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(course_id) DO UPDATE SET
            course_name=excluded.course_name,
            department=excluded.department,
            semester=excluded.semester,
            description=excluded.description,
            status=excluded.status,
            updated_at=excluded.updated_at
    """, (course_id.strip(), course_name.strip(), department.strip(),
          semester.strip(), description.strip(), status.strip() or 'active', now, now))
    db.commit()
    return get_course(course_id.strip())


def delete_course(course_id):
    db = connect()
    init_db()
    cur = db.execute('DELETE FROM courses WHERE course_id = ?', (course_id,))
    db.commit()
    return cur.rowcount > 0


# === Conversations & Messages ===

def create_conversation(title='Cuộc trò chuyện mới', course_id='', mode='rag', conv_id=None):
    db = connect()
    init_db()
    now = _utcnow()
    cid = conv_id or ('conv_' + uuid.uuid4().hex[:12])
    db.execute(
        'INSERT INTO conversations(id, title, course_id, mode, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)',
        (cid, (title or 'Cuộc trò chuyện mới')[:120], course_id or '', mode or 'rag', now, now),
    )
    db.commit()
    return get_conversation(cid)


def get_conversation(conv_id):
    init_db()
    db = connect()
    row = db.execute('SELECT * FROM conversations WHERE id = ?', (conv_id,)).fetchone()
    if not row:
        return None
    conv = dict(row)
    msgs = db.execute(
        'SELECT * FROM conversation_messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC',
        (conv_id,),
    ).fetchall()
    parsed = []
    for m in msgs:
        d = dict(m)
        try:
            d['citations'] = json.loads(d.pop('citations_json') or '[]')
        except json.JSONDecodeError:
            d['citations'] = []
        d['refused'] = bool(d.get('refused'))
        parsed.append(d)
    conv['messages'] = parsed
    return conv


def list_conversations(limit=50):
    init_db()
    rows = connect().execute(
        'SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?', (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def add_message(conv_id, role, content, citations=None, refused=False):
    db = connect()
    init_db()
    now = _utcnow()
    mid = 'msg_' + uuid.uuid4().hex[:12]
    db.execute(
        'INSERT INTO conversation_messages(id, conversation_id, role, content, citations_json, refused, created_at) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (mid, conv_id, role, content, json.dumps(citations or [], ensure_ascii=False), 1 if refused else 0, now),
    )
    db.execute('UPDATE conversations SET updated_at = ? WHERE id = ?', (now, conv_id))
    db.commit()
    return mid


def rate_message(message_id, rating):
    db = connect()
    init_db()
    cur = db.execute('UPDATE conversation_messages SET rating = ? WHERE id = ?', (rating, message_id))
    db.commit()
    return cur.rowcount > 0


def delete_conversation(conv_id):
    db = connect()
    init_db()
    db.execute('DELETE FROM conversation_messages WHERE conversation_id = ?', (conv_id,))
    cur = db.execute('DELETE FROM conversations WHERE id = ?', (conv_id,))
    db.commit()
    return cur.rowcount > 0


# === Saved Recommendations ===

def save_recommendation(content, citations=None, course_id='', course_name='', topic='', study_style=''):
    db = connect()
    init_db()
    rid = 'rec_' + uuid.uuid4().hex[:12]
    now = _utcnow()
    db.execute(
        'INSERT INTO saved_recommendations(id, course_id, course_name, topic, study_style, content, citations_json, status, created_at) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (rid, course_id or '', course_name or '', topic or '', study_style or '',
         content, json.dumps(citations or [], ensure_ascii=False), 'active', now),
    )
    db.commit()
    return get_recommendation(rid)


def get_recommendation(rec_id):
    init_db()
    row = connect().execute('SELECT * FROM saved_recommendations WHERE id = ?', (rec_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    try:
        d['citations'] = json.loads(d.pop('citations_json') or '[]')
    except json.JSONDecodeError:
        d['citations'] = []
    return d


def list_recommendations(limit=50):
    init_db()
    rows = connect().execute(
        'SELECT * FROM saved_recommendations ORDER BY created_at DESC LIMIT ?', (limit,)
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d['citations'] = json.loads(d.pop('citations_json') or '[]')
        except json.JSONDecodeError:
            d['citations'] = []
        out.append(d)
    return out


def update_recommendation_status(rec_id, status):
    db = connect()
    init_db()
    cur = db.execute('UPDATE saved_recommendations SET status = ? WHERE id = ?', (status, rec_id))
    db.commit()
    return cur.rowcount > 0
