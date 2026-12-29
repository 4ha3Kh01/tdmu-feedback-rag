"""Đánh giá câu trả lời: RAG so với LLM không RAG (chấm mù) và tỷ lệ từ chối.
  python -m eval.eval_generation make            tạo phiếu chấm (cần provider AI)
  python -m eval.eval_generation score f1.csv f2.csv f3.csv   tổng hợp điểm từ phiếu của từng người chấm
  python -m eval.eval_generation refusal         đo tỷ lệ từ chối đúng/sai"""
import random
import sys
import pandas as pd
from src.config import ROOT, AI_API_CONFIGURED, ollama_available
from src.rag import generator

RES = ROOT / 'eval' / 'results'
RES.mkdir(parents=True, exist_ok=True)
Q = pd.read_csv(ROOT / 'eval' / 'questions.csv')
METRICS = ['faith', 'rel', 'useful']      # độ trung thực, độ liên quan, độ hữu ích (thang 1-5)


def make(n=20):
    if not AI_API_CONFIGURED and not ollama_available():
        sys.exit('Cần cấu hình một provider AI hoặc khởi động Ollama để tạo phiếu.')
    rows, keys = [], []
    for i, r in enumerate(Q[Q['in_scope'] == 1].sample(n, random_state=0).itertuples(), 1):
        pair = [('RAG', generator.answer(r.question)['answer']),
                ('LLM', generator.llm('Bạn là trợ lý tư vấn học tập. Trả lời ngắn gọn bằng tiếng Việt.', r.question))]
        random.Random(i).shuffle(pair)                      # xáo thứ tự để chấm mù
        row = {'q_id': i, 'question': r.question, 'answer_A': pair[0][1], 'answer_B': pair[1][1]}
        row.update({m + '_' + side: '' for side in 'AB' for m in METRICS})
        rows.append(row)
        keys.append({'q_id': i, 'A': pair[0][0], 'B': pair[1][0]})
    pd.DataFrame(rows).to_csv(RES / 'rating_sheet.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(keys).to_csv(RES / 'rating_key.csv', index=False)
    print('Đã tạo rating_sheet.csv (gửi cho 3 người chấm) và rating_key.csv (GIỮ KÍN, không gửi).')


def score(paths):
    key = pd.read_csv(RES / 'rating_key.csv').set_index('q_id')
    rows = []
    for p in paths:
        for r in pd.read_csv(p).to_dict('records'):
            for side in 'AB':
                for m in METRICS:
                    rows.append({'system': key.loc[r['q_id'], side], 'metric': m,
                                 'score': pd.to_numeric(r[m + '_' + side], errors='coerce')})
    table = pd.DataFrame(rows).dropna().pivot_table(index='system', columns='metric', values='score', aggfunc='mean').round(2)
    table.to_csv(RES / 'generation_scores.csv')
    print(table)


def refusal():
    rows = [{'in_scope': r.in_scope, 'refused': generator.answer(r.question)['refused']} for r in Q.itertuples()]
    t = pd.DataFrame(rows).groupby('in_scope')['refused'].agg(['mean', 'count']).round(3)
    t.index = ['Ngoài phạm vi (cần từ chối, càng cao càng tốt)' if i == 0 else 'Trong phạm vi (không nên từ chối, càng thấp càng tốt)' for i in t.index]
    t.to_csv(RES / 'refusal.csv')
    print(t)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'make':
        make()
    elif cmd == 'score' and len(sys.argv) > 2:
        score(sys.argv[2:])
    elif cmd == 'refusal':
        refusal()
    else:
        sys.exit(__doc__)
