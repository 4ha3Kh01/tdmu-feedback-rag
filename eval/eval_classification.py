"""Accuracy và F1 của phân loại cảm xúc, chủ đề trên ~500 mẫu test.
Chạy: python -m eval.eval_classification [đường_dẫn_test.csv]"""
import os
import sys
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score
from src.config import ROOT, AI_API_CONFIGURED, data_csv, ollama_available
from src.sentiment.classify import classify_llm, classify_baseline


def main(test_path):
    test = pd.read_csv(test_path)
    test = test.sample(min(500, len(test)), random_state=42)
    train = pd.read_csv(data_csv())
    texts = test['text'].tolist()
    methods = {'TF-IDF + LogReg (mốc so sánh)': lambda: classify_baseline(texts, train)}
    if AI_API_CONFIGURED or ollama_available():
        methods['LLM prompt'] = lambda: classify_llm(texts, schema='legacy')
    else:
        print('Chưa cấu hình provider API: chỉ chạy mốc so sánh, chưa chạy LLM.')
    rows = []
    for name, run in methods.items():
        pairs = run()
        for i, col in enumerate(['sentiment', 'topic']):
            pred = [p[i] for p in pairs]
            rows.append({'method': name, 'task': col, 'n': len(test),
                         'accuracy': accuracy_score(test[col], pred),
                         'macro_f1': f1_score(test[col], pred, average='macro'),
                         'weighted_f1': f1_score(test[col], pred, average='weighted')})
    out = pd.DataFrame(rows).round(3)
    (ROOT / 'eval' / 'results').mkdir(parents=True, exist_ok=True)
    out.to_csv(ROOT / 'eval' / 'results' / 'classification.csv', index=False)
    print(out.to_string(index=False))


if __name__ == '__main__':
    path = sys.argv[1] if len(sys.argv) > 1 else ROOT / 'data' / 'processed' / 'test.csv'
    if not os.path.exists(path):
        sys.exit('Chưa có test.csv: chạy "python -m src.ingestion.prepare" trước.')
    main(path)
