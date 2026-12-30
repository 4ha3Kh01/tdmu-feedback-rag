"""Nạp CSV (lược đồ cũ hoặc lược đồ EduThinks) vào ChromaDB và SQLite.
Chạy: python -m src.ingestion.index [embedder] [đường_dẫn_csv]
"""
import sys
from pathlib import Path
import pandas as pd
from src import database
from src.config import data_csv, ALL_TOPICS, SENTS
from src.rag import store
from src.ingestion.splitter import recursive_split
from src.sentiment.classify import anonymize_text, classify_local_base44, normalize_vi_text


def normalize_dataframe(df):
    """Chuẩn hóa DataFrame từ cả định dạng UIT-VSFC cũ lẫn CSV EduThinks."""
    out = pd.DataFrame()
    if 'content' in df.columns and 'text' not in df.columns:
        out['text'] = df['content'].fillna('').astype(str)
    else:
        out['text'] = df['text'].fillna('').astype(str)

    if 'feedback_id' in df.columns and 'id' not in df.columns:
        out['id'] = df['feedback_id'].fillna('').astype(str)
    elif 'id' in df.columns:
        out['id'] = df['id'].fillna('').astype(str)
    else:
        out['id'] = [f'row_{i:05d}' for i in range(len(df))]

    out['sentiment'] = df['sentiment'].fillna('').astype(str) if 'sentiment' in df.columns else ''
    out['topic'] = df['topic'].fillna('').astype(str) if 'topic' in df.columns else ''
    out['source'] = df['source'].fillna('user').astype(str) if 'source' in df.columns else 'user'

    for col, default in [
        ('course_id', ''),
        ('course_name', ''),
        ('semester', ''),
        ('aspect', ''),
        ('anonymized', 'yes'),
        ('created_at', ''),
    ]:
        out[col] = df[col].fillna(default).astype(str) if col in df.columns else default

    out = out[out['text'].str.split().str.len() >= 3].copy()
    records = []
    for row in out.to_dict('records'):
        cleaned, _, _ = anonymize_text(row['text'])
        cleaned = normalize_vi_text(cleaned)
        if row['sentiment'] not in SENTS or row['topic'] not in ALL_TOPICS:
            auto_sent, auto_topic = classify_local_base44(cleaned)
            if row['sentiment'] not in SENTS:
                row['sentiment'] = auto_sent
            if row['topic'] not in ALL_TOPICS:
                row['topic'] = auto_topic
        base_id = row['id'] or f'row_{len(records):05d}'
        row['data_origin'] = 'demo' if row['source'] == 'mau-minh-hoa' else 'real'
        if not row['created_at']:
            row.pop('created_at', None)
        chunks = recursive_split(cleaned, chunk_size=500, chunk_overlap=80)
        if len(chunks) <= 1:
            row['id'] = base_id
            row['text'] = cleaned
            records.append(row)
        else:
            for ci, chunk in enumerate(chunks):
                item = dict(row)
                item['id'] = f'{base_id}_c{ci}'
                item['text'] = chunk
                records.append(item)
    return records

def keep_user_changes(rows):
    """Dữ liệu người dùng trong SQLite được ưu tiên hơn CSV; ý kiến đã xóa không nạp lại."""
    edited, deleted = database.user_changes()
    merged = {r['id']: r for r in rows if r['id'] not in deleted}
    merged.update({r['id']: r for r in edited})
    return list(merged.values())

def build_vectors(embedder, path=None):
    """Nạp riêng collection của một embedder để đánh giá, không đụng tới SQLite."""
    rows = keep_user_changes(normalize_dataframe(pd.read_csv(path or data_csv())))
    store.upsert_many(rows, embedder=embedder, persist=False)


def main(embedder=None, path=None):
    use_default = path is None
    path = Path(path) if path is not None else data_csv()
    df = pd.read_csv(path)
    test_csv = path.parent / 'test.csv'
    if use_default and path.name == 'feedback.csv' and test_csv.exists():
        df = pd.concat([df, pd.read_csv(test_csv)], ignore_index=True)
    rows = keep_user_changes(normalize_dataframe(df))
    store.reconcile_collection(rows, embedder=embedder)
    store.upsert_many(rows, embedder=embedder)
    print('Đã nạp', store.count(embedder), 'ý kiến từ', path)


if __name__ == '__main__':
    main(*sys.argv[1:3])
