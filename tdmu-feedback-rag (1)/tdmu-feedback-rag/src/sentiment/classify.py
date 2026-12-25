import json
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from src.config import SENTS, ALL_TOPICS, AI_API_CONFIGURED, ollama_available, to_base44_topic
from src.rag.generator import llm

SYSTEM = (
    'Bạn phân loại phản hồi của sinh viên. Với mỗi câu trong danh sách, trả về cặp [cảm xúc, chủ đề].\n'
    'cảm xúc: ' + ' | '.join(SENTS) + '\n'
    'chủ đề: course_content (nội dung môn học, chương trình) | '
    'teaching_method (giảng viên, cách giảng dạy) | '
    'learning_materials (học liệu, giáo trình, slide, ví dụ) | '
    'assessment (bài tập, kiểm tra, thi, chấm điểm) | '
    'facilities (phòng học, phòng máy, wifi, thiết bị) | '
    'other (còn lại)\n'
    'Chỉ trả về một JSON array các cặp, đúng thứ tự và đúng số lượng câu, không giải thích.\n'
    'Ví dụ: [["negative","facilities"],["positive","teaching_method"]]'
)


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


# Luật từ khóa tương thích ngược với nhãn UIT-VSFC (facility / lecturer / training_program / other).
_TOPIC_RULES = {
    'facility': ('phòng', 'máy', 'wifi', 'internet', 'mạng', 'thiết bị', 'cơ sở', 'thư viện', 'bàn ghế', 'điều hòa', 'máy chiếu'),
    'lecturer': ('giảng viên', 'thầy', 'cô', 'giảng dạy', 'giảng bài', 'giáo viên', 'tận tâm', 'phương pháp dạy'),
    'training_program': ('chương trình', 'học phần', 'môn học', 'bài tập', 'tài liệu', 'giáo trình', 'nội dung', 'đề thi', 'chương trình đào tạo', 'slide', 'kiểm tra'),
}

# Luật từ khóa chi tiết cho 6 chủ đề của https://smart-edu-insights.base44.app/.
_BASE44_TOPIC_RULES = {
    'facilities': ('phòng', 'máy tính', 'phòng máy', 'wifi', 'internet', 'mạng', 'thiết bị', 'cơ sở vật chất', 'thư viện', 'bàn ghế', 'điều hòa', 'máy chiếu'),
    'learning_materials': ('tài liệu', 'giáo trình', 'slide', 'học liệu', 'sách', 'video', 'tham khảo', 'ví dụ có lời giải', 'nguồn đọc'),
    'assessment': ('đề thi', 'kiểm tra', 'chấm điểm', 'điểm số', 'rubric', 'thi cuối kỳ', 'giữa kỳ', 'đánh giá', 'bài kiểm tra', 'đồ án'),
    'teaching_method': ('giảng viên', 'thầy', 'cô', 'giảng dạy', 'giảng bài', 'giáo viên', 'phương pháp', 'truyền đạt', 'tương tác', 'tận tâm', 'tốc độ giảng'),
    'course_content': ('chương trình', 'học phần', 'môn học', 'nội dung', 'kiến thức', 'lý thuyết', 'thực hành', 'bài tập', 'lộ trình', 'tín chỉ'),
}


def _detect_sentiment(text):
    negative_phrases = (
        'chưa rõ ràng', 'không rõ ràng', 'chưa tốt', 'không tốt', 'không hay',
        'không dễ hiểu', 'chưa dễ hiểu', 'không thích', 'chưa hài lòng',
        'không hài lòng', 'không hữu ích', 'chưa hợp lý', 'không đầy đủ',
        'không cập nhật', 'chưa nhiệt tình', 'không nhiệt tình', 'khó hiểu',
        'quá nhanh', 'lỗi thời', 'khó khăn',
    )
    negative_words = (
        'chậm', 'khó', 'tệ', 'không', 'thiếu', 'nhiều', 'kém', 'bất tiện',
        'chưa', 'phàn nàn', 'trễ', 'ồn', 'áp lực',
    )
    positive_words = (
        'tốt', 'hay', 'dễ', 'hiểu', 'thích', 'nhiệt tình', 'hài lòng',
        'tích cực', 'rõ ràng', 'hữu ích', 'tận tâm', 'hợp lý', 'đầy đủ', 'cập nhật',
    )
    neg = 0
    cleaned = text
    for phrase in negative_phrases:
        if phrase in cleaned:
            neg += 2
            cleaned = cleaned.replace(phrase, ' ')
    neg += sum(1 for word in negative_words if word in cleaned)
    pos = sum(1 for word in positive_words if word in cleaned)
    return 'positive' if pos > neg else 'negative' if neg > pos else 'neutral'


def classify_local(text):
    """Phân loại offline trả về [sentiment, topic] theo bộ nhãn UIT-VSFC cũ."""
    lowered = text.lower()
    topic_scores = {
        topic: sum(1 for word in words if word in lowered)
        for topic, words in _TOPIC_RULES.items()
    }
    topic = max(topic_scores, key=topic_scores.get) if max(topic_scores.values()) else 'other'
    return [_detect_sentiment(lowered), topic]


def classify_local_base44(text):
    """Phân loại offline trả về [sentiment, topic] theo 6 chủ đề của Base44 EduThinks."""
    lowered = text.lower()
    topic_scores = {
        topic: sum(1 for word in words if word in lowered)
        for topic, words in _BASE44_TOPIC_RULES.items()
    }
    topic = max(topic_scores, key=topic_scores.get) if max(topic_scores.values()) else 'other'
    return [_detect_sentiment(lowered), topic]


def classify_one(text, schema='base44'):
    """Phân loại một ý kiến: thử mọi provider AI đã cấu hình (Anthropic/Gemini/Groq/Ollama), fallback offline."""
    if AI_API_CONFIGURED or ollama_available():
        try:
            pair = classify_llm([text])[0]
            if pair[0] in SENTS and pair[1] in ALL_TOPICS:
                topic = to_base44_topic(pair[1]) if schema == 'base44' else pair[1]
                return [pair[0], topic]
        except Exception:
            pass
    return classify_local_base44(text) if schema == 'base44' else classify_local(text)


_PII_PATTERNS = (
    ('email', r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', '[email đã ẩn]'),
    ('phone', r'(?:\+?84|0)(?:[\s.-]?\d){9,10}\b', '[số điện thoại đã ẩn]'),
    ('url', r'https?://\S+', '[liên kết đã ẩn]'),
    ('id_number', r'\b\d{6,}\b', '[mã định danh đã ẩn]'),
)


def anonymize_text(text):
    """Ẩn danh hóa email, số điện thoại, URL và chuỗi số dài giống MSSV/CMND.
    Trả về tuple (văn_bản_đã_ẩn, danh_sách_redactions, tổng_số_lần_ẩn).
    """
    result = str(text or '')
    redactions = []
    for kind, pattern, replacement in _PII_PATTERNS:
        matches = re.findall(pattern, result, flags=re.I)
        if matches:
            result = re.sub(pattern, replacement, result, flags=re.I)
            redactions.append({'type': kind, 'count': len(matches), 'replacement': replacement})
    total = sum(r['count'] for r in redactions)
    return result, redactions, total


def check_sensitive(text):
    """Cảnh báo dữ liệu nhạy cảm đơn giản; không lưu tên, mã số hoặc liên hệ."""
    patterns = (
        r'\b\d{6,}\b',
        r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',
        r'(?:\+?84|0)\d{9,10}\b',
    )
    return any(re.search(pattern, text, flags=re.I) for pattern in patterns)
