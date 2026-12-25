import random
import chromadb
from chromadb.config import Settings
from src.config import CHROMA_DIR, EMBEDDER, topic_equivalents
from src.rag.embedder import embed

_client = chromadb.PersistentClient(path=CHROMA_DIR, settings=Settings(anonymized_telemetry=False))
_colls = {}

_META_KEYS = ('course_id', 'course_name', 'semester', 'aspect', 'anonymized', 'verification_status', 'data_origin')


def _coll(embedder=None):
    """Mỗi embedder một collection riêng để không bị lệch số chiều vector."""
    name = embedder or EMBEDDER
    if name not in _colls:
        _colls[name] = _client.get_or_create_collection('feedback_' + name, metadata={'hnsw:space': 'cosine'})
    return _colls[name]


def _where(topic=None, sentiment=None, course_id=None, semester=None, source=None):
    conds = []
    if topic:
        equiv = topic_equivalents(topic)
        conds.append({'topic': equiv[0]} if len(equiv) == 1 else {'topic': {'$in': equiv}})
    if sentiment:
        conds.append({'sentiment': sentiment})
    if course_id:
        conds.append({'course_id': course_id})
    if semester:
        conds.append({'semester': semester})
    if source:
        conds.append({'source': source})
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {'$and': conds}


def _build_metadata(r):
    meta = {
        'topic': r['topic'],
        'sentiment': r['sentiment'],
        'source': r.get('source') or 'UIT-VSFC',
    }
    for k in _META_KEYS:
        val = r.get(k)
        if val is not None and str(val) != '':
            meta[k] = str(val)
    return meta


def count(embedder=None):
    return _coll(embedder).count()


def add_many(rows, batch=500, embedder=None, actor='ingestion'):
    """rows: list dict có id, text, topic, sentiment, source (và các trường Base44 tùy chọn)."""
    if not rows:
        return
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        _coll(embedder).add(
            ids=[r['id'] for r in part],
            documents=[r['text'] for r in part],
            embeddings=embed([r['text'] for r in part], 'passage', embedder),
            metadatas=[_build_metadata(r) for r in part],
        )
    from src import database
    database.init_db()
    for r in rows:
        database.upsert_feedback(r, actor=actor)


def upsert_many(rows, batch=500, embedder=None, actor=None):
    """Thêm mới hoặc cập nhật theo ID, thay vì bỏ qua khi collection đã có dữ liệu."""
    if not rows:
        return
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        c = _coll(embedder)
        c.upsert(
            ids=[r['id'] for r in part],
            documents=[r['text'] for r in part],
            embeddings=embed([r['text'] for r in part], 'passage', embedder),
            metadatas=[_build_metadata(r) for r in part],
        )
    from src import database
    database.init_db()
    if actor:
        for r in rows:
            database.upsert_feedback(r, actor=actor)
    else:
        database.sync_feedback(rows)


def sync_database(embedder=None):
    """Khôi phục bản ghi quản trị từ ChromaDB hiện có mà không làm mất cột mở rộng SQLite."""
    from src import database
    database.init_db()
    r = _coll(embedder).get(include=['documents', 'metadatas'])
    rows = []
    for item_id, text, metadata in zip(r['ids'], r['documents'], r['metadatas']):
        row = {
            'id': item_id,
            'text': text,
            'topic': metadata['topic'],
            'sentiment': metadata['sentiment'],
            'source': metadata.get('source', 'unknown'),
        }
        for k in _META_KEYS:
            if k in metadata:
                row[k] = metadata[k]
        rows.append(row)
    database.sync_feedback(rows)


def delete(item_id):
    deleted = False
    for name in ['hash', 'e5', 'bge', 'minilm']:
        c = _coll(name)
        if c.get(ids=[item_id])['ids']:
            c.delete(ids=[item_id])
            deleted = True
    from src import database
    deleted = database.delete_feedback(item_id) or deleted
    return deleted


def _hit_from_entry(item_id, doc, meta, dist=None):
    hit = {
        'id': item_id,
        'feedback_id': item_id,
        'text': doc,
        'content': doc,
        'topic': meta['topic'],
        'sentiment': meta['sentiment'],
        'source': meta.get('source', 'unknown'),
        'score': None if dist is None else round(1 - dist, 3),
    }
    for k in _META_KEYS:
        if meta.get(k):
            hit[k] = meta[k]
    return hit


def search(question, k=5, topic=None, sentiment=None, embedder=None,
           course_id=None, semester=None, source=None):
    c = _coll(embedder)
    total = c.count()
    if total == 0:
        return []
    n_results = min(max(int(k), 1), total)
    where = _where(topic, sentiment, course_id, semester, source)
    try:
        r = c.query(
            query_embeddings=embed([question], 'query', embedder),
            n_results=n_results,
            where=where,
        )
    except Exception:
        return []
    if not r['ids'] or not r['ids'][0]:
        return []
    hits = [
        _hit_from_entry(i, d, m, dist)
        for i, d, m, dist in zip(r['ids'][0], r['documents'][0], r['metadatas'][0], r['distances'][0])
    ]
    # Reranking đơn giản: trùng từ khóa tên chủ đề/phần cốt lõi được cộng điểm nhỏ.
    terms = set(question.lower().split())
    for hit in hits:
        overlap = sum(1 for term in terms if len(term) >= 3 and term in hit['text'].lower())
        hit['score'] = round(hit['score'] + overlap * 0.02, 3)
    hits.sort(key=lambda h: h['score'], reverse=True)
    # Loại trùng lặp gần nhau để ngữ cảnh không lặp lại.
    unique, seen = [], set()
    for hit in hits:
        normalized = ' '.join(hit['text'].lower().split())
        if normalized not in seen:
            seen.add(normalized)
            unique.append(hit)
    return unique[:k]


def sample(topic=None, sentiment=None, n=20, embedder=None,
           course_id=None, semester=None, source=None):
    """Lấy ngẫu nhiên n ý kiến theo bộ lọc (dùng cho tổng quan, không cần tìm theo câu hỏi)."""
    where = _where(topic, sentiment, course_id, semester, source)
    r = _coll(embedder).get(where=where, include=['documents', 'metadatas'])
    rows = [
        _hit_from_entry(i, d, m, None)
        for i, d, m in zip(r['ids'], r['documents'], r['metadatas'])
    ]
    return random.Random(1).sample(rows, min(n, len(rows)))


def all_metadata(embedder=None, topic=None, sentiment=None,
                 course_id=None, semester=None, source=None):
    where = _where(topic, sentiment, course_id, semester, source)
    return _coll(embedder).get(where=where, include=['metadatas'])['metadatas']
