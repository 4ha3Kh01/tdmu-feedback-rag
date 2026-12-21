"""Nạp CSV vào ChromaDB. Chạy: python -m src.ingestion.index [embedder] [đường_dẫn_csv]"""
import sys
import pandas as pd
from src.config import data_csv
from src.rag import store


def main(embedder=None, path=None):
    path = path or data_csv()
    df = pd.read_csv(path)
    df = df[df['text'].astype(str).str.split().str.len() >= 3]
    if 'source' not in df:
        df['source'] = 'user'
    rows = df.to_dict('records')
    store.upsert_many(rows, embedder=embedder)
    print('Đã nạp', store.count(embedder), 'ý kiến từ', path)


if __name__ == '__main__':
    main(*sys.argv[1:3])
