"""Precision@k, Recall@k và Hit@k: so sánh embedder x k.
Chạy: python -m eval.eval_retrieval [embedder1,embedder2]   (mặc định hash,e5)
Một đoạn truy hồi được coi là liên quan nếu nhãn chủ đề (và cảm xúc, nếu có) khớp nhãn kỳ vọng của câu hỏi."""
import sys
import pandas as pd
from src.config import ROOT
from src.ingestion import index
from src.rag import store


def main(embedders, ks=(3, 5)):
    q = pd.read_csv(ROOT / 'eval' / 'questions.csv')
    q = q[q['in_scope'] == 1]
    rows = []
    for emb in embedders:
        try:
            index.build_vectors(emb)                          # chỉ nạp vector, không ghi vào SQLite
            all_meta = store.all_metadata(embedder=emb)
            for k in ks:
                prec, rec, hit = [], [], []
                for r in q.itertuples():
                    hits = store.search(r.question, k, embedder=emb)
                    rel = [
                        h['topic'] == r.expected_topic
                        and (pd.isna(r.expected_sentiment) or h['sentiment'] == r.expected_sentiment)
                        for h in hits
                    ]
                    total_rel = sum(
                        1 for m in all_meta
                        if m['topic'] == r.expected_topic
                        and (pd.isna(r.expected_sentiment) or m['sentiment'] == r.expected_sentiment)
                    )
                    prec.append(sum(rel) / k)
                    rec.append((sum(rel) / min(total_rel, k)) if total_rel > 0 else 0.0)
                    hit.append(any(rel))
                rows.append({
                    'embedder': emb,
                    'k': k,
                    'n_questions': len(q),
                    'precision_at_k': sum(prec) / len(prec),
                    'recall_at_k': sum(rec) / len(rec),
                    'hit_at_k': sum(hit) / len(hit),
                })
        except Exception as e:
            print('Bỏ qua embedder', emb, ':', e)
    out = pd.DataFrame(rows).round(3)
    (ROOT / 'eval' / 'results').mkdir(parents=True, exist_ok=True)
    out.to_csv(ROOT / 'eval' / 'results' / 'retrieval.csv', index=False)
    print(out.to_string(index=False))


if __name__ == '__main__':
    main(sys.argv[1].split(',') if len(sys.argv) > 1 else ['hash', 'e5'])
