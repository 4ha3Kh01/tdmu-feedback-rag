import json
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from src.config import SENTS, API_KEY
from src.rag.generator import llm

SYSTEM = ('Bạn phân loại phản hồi của sinh viên. Với mỗi câu trong danh sách, trả về cặp [cảm xúc, chủ đề].\n'
          'cảm xúc: ' + ' | '.join(SENTS) + '\n'
          'chủ đề: lecturer (giảng viên) | training_program (nội dung môn học, chương trình, tài liệu, bài tập) | '
          'facility (phòng học, phòng máy, wifi, thiết bị) | other (còn lại)\n'
          'Chỉ trả về một JSON array các cặp, đúng thứ tự và đúng số lượng câu, không giải thích.\n'
          'Ví dụ: [["negative","facility"],["positive","lecturer"]]')


def classify_llm(texts, batch=20):
    """Phân loại bằng prompt LLM. Trả về list [cảm xúc, chủ đề]; lô lỗi được gán 'invalid'."""
    out = []
    for i in range(0, len(texts), batch):
        part = texts[i:i + batch]
        try:
            reply = llm(SYSTEM, '\n'.join(str(j + 1) + '. ' + t for j, t in enumerate(part)), 600)
        except Exception as e:
            reply = 'lỗi gọi AI: ' + str(e)
        if reply is None:
            raise RuntimeError('Cần cấu hình một provider AI để phân loại bằng LLM')
        try:
            pairs = json.loads(reply[reply.find('['): reply.rfind(']') + 1])
            assert len(pairs) == len(part)
        except Exception:
            print('Lô', i // batch + 1, 'trả về sai định dạng:', reply[:80])
            pairs = [['invalid', 'invalid']] * len(part)
        out += pairs
    return out


def classify_baseline(texts, train_df):
    """Mốc so sánh chạy offline: TF-IDF + Logistic Regression, học từ chính bộ dữ liệu."""
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    x = vec.fit_transform(train_df['text'])
    sent = LogisticRegression(max_iter=500).fit(x, train_df['sentiment'])
    topic = LogisticRegression(max_iter=500).fit(x, train_df['topic'])
    xt = vec.transform(texts)
    return [list(p) for p in zip(sent.predict(xt), topic.predict(xt))]


_TOPIC_RULES = {
    'facility': ('phòng', 'máy', 'wifi', 'internet', 'mạng', 'thiết bị', 'cơ sở', 'thư viện', 'bàn ghế', 'điều hòa'),
    'lecturer': ('giảng viên', 'thầy', 'cô', 'giảng dạy', 'giảng bài', 'giáo viên'),
    'training_program': ('chương trình', 'học phần', 'môn học', 'bài tập', 'tài liệu', 'nội dung', 'đề thi', 'chương trình đào tạo'),
}


def classify_local(text):
    text = text.lower()
    topic_scores = {
        topic: sum(1 for word in words if word in text)
        for topic, words in _TOPIC_RULES.items()
    }
    topic = max(topic_scores, key=topic_scores.get) if max(topic_scores.values()) else 'other'

    negative_words = ('chậm', 'khó', 'tệ', 'không', 'thiếu', 'nhiều', 'kém', 'bất tiện', 'chưa', 'phàn nàn', 'khó khăn')
    positive_words = ('tốt', 'hay', 'dễ', 'hiểu', 'thích', 'nhiệt tình', 'hài lòng', 'tích cực', 'rõ ràng')
    neg = sum(1 for word in negative_words if word in text)
    pos = sum(1 for word in positive_words if word in text)
    sentiment = 'positive' if pos > neg else 'negative' if neg > pos else 'neutral'
    return [sentiment, topic]


def classify_one(text):
    """Phân loại một ý kiến: thử LLM khi có API key, luôn có fallback offline."""
    if API_KEY:
        try:
            pair = classify_llm([text])[0]
            if pair[0] in SENTS and pair[1] in ('lecturer', 'training_program', 'facility', 'other'):
                return pair
        except Exception:
            pass
    return classify_local(text)


def check_sensitive(text):
    """Cảnh báo dữ liệu nhạy cảm đơn giản; không lưu tên, mã số hoặc liên hệ."""
    patterns = (
        r'\b\d{6,}\b',
        r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',
        r'(?:\+?84|0)\d{9,10}\b',
    )
    return any(re.search(pattern, text, flags=re.I) for pattern in patterns)
