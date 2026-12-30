"""Đo độ trễ truy hồi (retrieval latency) để kiểm thử hiệu năng hệ thống.
Chạy: python -m eval.eval_benchmark [embedder] [top_k]
"""
import statistics
import sys
import time
import pandas as pd
from src.config import ROOT, EMBEDDER, TOP_K
from src.rag import store


def main(embedder=None, top_k=None):
    emb = embedder or EMBEDDER
    k = int(top_k or TOP_K)
    q = pd.read_csv(ROOT / 'eval' / 'questions.csv')
    questions = q[q['in_scope'] == 1]['question'].tolist()
    times_ms = []
    # Warm-up 1 truy vấn
    if questions:
        store.search(questions[0], k, embedder=emb)
    for text in questions:
        t0 = time.perf_counter()
        store.search(text, k, embedder=emb)
        times_ms.append((time.perf_counter() - t0) * 1000)

    times_ms.sort()
    p50 = statistics.median(times_ms)
    p95 = times_ms[int(0.95 * (len(times_ms) - 1))]
    summary = {
        'embedder': emb,
        'docs_count': store.count(emb),
        'n_queries': len(times_ms),
        'top_k': k,
        'mean_ms': round(statistics.mean(times_ms), 2),
        'p50_ms': round(p50, 2),
        'p95_ms': round(p95, 2),
        'max_ms': round(max(times_ms), 2),
    }
    (ROOT / 'eval' / 'results').mkdir(parents=True, exist_ok=True)
    out = pd.DataFrame([summary])
    out.to_csv(ROOT / 'eval' / 'results' / 'benchmark.csv', index=False)
    print(out.to_string(index=False))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else None, sys.argv[2] if len(sys.argv) > 2 else None)
