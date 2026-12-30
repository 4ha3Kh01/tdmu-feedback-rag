"""Tính độ đồng thuận gán nhãn (Cohen's kappa) giữa 2 người gán nhãn.
Chạy: python -m eval.eval_iaa file_a.csv file_b.csv [id_col]
Cả hai file CSV cần có cột id (hoặc id_col) và các cột sentiment, topic.
"""
import sys
import pandas as pd
from sklearn.metrics import cohen_kappa_score, accuracy_score


def main(path_a, path_b, id_col='id'):
    a = pd.read_csv(path_a)
    b = pd.read_csv(path_b)
    merged = a.merge(b, on=id_col, suffixes=('_a', '_b'))
    if merged.empty:
        sys.exit('Không tìm thấy bản ghi trùng khớp theo cột ' + id_col)
    print(f'Số mẫu đối chiếu: {len(merged)}')
    for col in ('sentiment', 'topic'):
        ca, cb = f'{col}_a', f'{col}_b'
        if ca in merged.columns and cb in merged.columns:
            kappa = cohen_kappa_score(merged[ca].fillna(''), merged[cb].fillna(''))
            agree = accuracy_score(merged[ca].fillna(''), merged[cb].fillna(''))
            print(f'- {col}: agreement={agree:.3f}, cohen_kappa={kappa:.3f}')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit('Cách dùng: python -m eval.eval_iaa file_a.csv file_b.csv [id_col]')
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else 'id')
