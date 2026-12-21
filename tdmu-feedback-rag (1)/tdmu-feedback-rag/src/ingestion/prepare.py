"""Tải bộ UIT-VSFC từ Hugging Face, làm sạch, lưu feedback.csv (train+validation, nạp vào kho) và test.csv (đánh giá). Chạy 1 lần."""
import pandas as pd
from datasets import load_dataset
from src.config import ROOT

NAME = 'uitnlp/vietnamese_students_feedback'
SENT = ['negative', 'neutral', 'positive']
TOPIC = ['lecturer', 'training_program', 'facility', 'other']


def clean(s):
    s = ' '.join(s.split())
    for p in '.,!?;:':
        s = s.replace(' ' + p, p)
    return s


def main():
    try:
        ds = load_dataset(NAME)
    except Exception:                      # datasets bản mới không chạy được script cũ
        ds = load_dataset(NAME, revision='refs/convert/parquet')
    folder = ROOT / 'data' / 'processed'
    for name, splits, prefix in [('feedback', ['train', 'validation'], 'vsfc'), ('test', ['test'], 'test')]:
        df = pd.concat([ds[s].to_pandas() for s in splits], ignore_index=True)
        df['id'] = [prefix + '_%05d' % i for i in range(len(df))]
        df['text'] = df['sentence'].map(clean)
        df['sentiment'] = df['sentiment'].map(lambda i: SENT[i])
        df['topic'] = df['topic'].map(lambda i: TOPIC[i])
        df['source'] = 'UIT-VSFC'
        df[['id', 'text', 'sentiment', 'topic', 'source']].to_csv(folder / (name + '.csv'), index=False)
        print('Đã lưu', len(df), 'dòng vào', folder / (name + '.csv'))


if __name__ == '__main__':
    main()
