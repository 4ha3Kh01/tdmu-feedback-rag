import random
import chromadb
from chromadb.config import Settings
from src.config import CHROMA_DIR, EMBEDDER
from src.rag.embedder import embed

_client = chromadb.PersistentClient(path=CHROMA_DIR, settings=Settings(anonymized_telemetry=False))
_colls = {}


def _coll(embedder=None):
    """Mỗi embedder một collection riêng để không bị lệch số chiều vector."""
    name = embedder or EMBEDDER
    if name not in _colls:
        _colls[name] = _client.get_or_create_collection('feedback_' + name, metadata={'hnsw:space': 'cosine'})
    return _colls[name]


def _where(topic, sentiment):
    conds = []
    if topic:
        conds.append({'topic': topic})
    if sentiment:
        conds.append({'sentiment': sentiment})
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {'$and': conds}


def count(embedder=None):
    return _coll(embedder).count()


def add_many(rows, batch=500, embedder=None, actor='ingestion'):
    """rows: list dict có id, text, topic, sentiment, source."""
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        _coll(embedder).add(ids=[r['id'] for r in part],
                            documents=[r['text'] for r in part],
                            embeddings=embed([r['text'] for r in part], 'passage', embedder),
                            metadatas=[{'topic': r['topic'], 'sentiment': r['sentiment'], 'source': r.get('source', 'UIT-VSFC')}
                                       for r in part])
    from src import database
    database.init_db()
    for r in rows:
        database.upsert_feedback(r, actor=actor)


def upsert_many(rows, batch=500, embedder=None, actor=None):
    """Thêm mới hoặc cập nhật theo ID, thay vì bỏ qua khi collection đã có dữ liệu."""
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        c = _coll(embedder)
        c.upsert(ids=[r['id'] for r in part],
                 documents=[r['text'] for r in part],
                 embeddings=embed([r['text'] for r in part], 'passage', embedder),
                 metadatas=[{'topic': r['topic'], 'sentiment': r['sentiment'],
                             'source': r.get('source', 'UIT-VSFC')} for r in part])
    from src import database
    database.init_db()
    if actor:
        for r in rows:
            database.upsert_feedback(r, actor=actor)
    else:
        database.sync_feedback(rows)


def sync_database(embedder=None):
    """Khôi phục bản ghi quản trị từ ChromaDB hiện có."""
    from src import database
    database.init_db()
    r = _coll(embedder).get(include=['documents', 'metadatas'])
    rows = [
        {'id': item_id, 'text': text, 'topic': metadata['topic'],
         'sentiment': metadata['sentiment'], 'source': metadata.get('source', 'unknown')}
        for item_id, text, metadata
        in zip(r['ids'], r['documents'], r['metadatas'])
    ]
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


def search(question, k=5, topic=None, sentiment=None, embedder=None):
    r = _coll(embedder).query(query_embeddings=embed([question], 'query', embedder), n_results=k,
                              where=_where(topic, sentiment))
    hits = [{'id': i, 'text': d, 'topic': m['topic'], 'sentiment': m['sentiment'],
             'score': round(1 - dist, 3)}
            for i, d, m, dist in zip(r['ids'][0], r['documents'][0], r['metadatas'][0], r['distances'][0])]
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


def sample(topic=None, sentiment=None, n=20):
    """Lấy ngẫu nhiên n ý kiến theo bộ lọc (dùng cho tổng quan, không cần tìm theo câu hỏi)."""
    r = _coll().get(where=_where(topic, sentiment), include=['documents', 'metadatas'])
    rows = [{'id': i, 'text': d, 'topic': m['topic'], 'sentiment': m['sentiment'], 'score': None}
            for i, d, m in zip(r['ids'], r['documents'], r['metadatas'])]
    return random.Random(1).sample(rows, min(n, len(rows)))


def all_metadata():
    return _coll().get(include=['metadatas'])['metadatas']
