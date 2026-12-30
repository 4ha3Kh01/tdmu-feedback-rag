import json
import re
import unicodedata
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


LEGACY_SYSTEM = (
    'Bạn phân loại phản hồi của sinh viên. Với mỗi câu trong danh sách, trả về cặp [cảm xúc, chủ đề].\n'
    'cảm xúc: ' + ' | '.join(SENTS) + '\n'
    'chủ đề: lecturer (giảng viên, cách giảng dạy) | '
    'training_program (chương trình, môn học, tài liệu, bài tập, thi cử) | '
    'facility (phòng học, phòng máy, wifi, thiết bị) | '
    'other (còn lại)\n'
    'Chỉ trả về một JSON array các cặp, đúng thứ tự và đúng số lượng câu, không giải thích.\n'
    'Ví dụ: [["negative","facility"],["positive","lecturer"]]'
)


def classify_llm(texts, batch=20, schema='base44'):
    """Phân loại bằng prompt LLM. Trả về list [cảm xúc, chủ đề]; lô lỗi được gán 'invalid'."""
    out = []
    for i in range(0, len(texts), batch):
        part = texts[i:i + batch]
        try:
            reply = llm(LEGACY_SYSTEM if schema == 'legacy' else SYSTEM, '\n'.join(str(j + 1) + '. ' + t for j, t in enumerate(part)), 600)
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

# Luật từ khóa chi tiết cho 6 chủ đề EduThinks.
_BASE44_TOPIC_RULES = {
    'facilities': ('phòng', 'máy tính', 'phòng máy', 'wifi', 'internet', 'mạng', 'thiết bị', 'cơ sở vật chất', 'thư viện', 'bàn ghế', 'điều hòa', 'máy chiếu'),
    'learning_materials': ('tài liệu', 'giáo trình', 'slide', 'học liệu', 'sách', 'video', 'tham khảo', 'ví dụ có lời giải', 'nguồn đọc'),
    'assessment': ('đề thi', 'kiểm tra', 'chấm điểm', 'điểm số', 'rubric', 'thi cuối kỳ', 'giữa kỳ', 'đánh giá', 'bài kiểm tra', 'đồ án'),
    'teaching_method': ('giảng viên', 'thầy', 'cô', 'giảng dạy', 'giảng bài', 'giáo viên', 'phương pháp', 'truyền đạt', 'tương tác', 'tận tâm', 'tốc độ giảng'),
    'course_content': ('chương trình', 'học phần', 'môn học', 'nội dung', 'kiến thức', 'lý thuyết', 'thực hành', 'bài tập', 'lộ trình', 'tín chỉ'),
}

_NEGATIVE = (
    'yếu', 'bẩn', 'chán', 'dở', 'khó', 'khó khăn', 'khó hiểu', 'tệ', 'kém', 'thiếu', 'chậm', 'trễ', 'muộn', 'ồn', 'nóng', 'mờ', 'cũ',
    'hỏng', 'lỗi', 'lỗi thời', 'chập chờn', 'bất tiện', 'áp lực', 'phàn nàn', 'nhàm chán',
    'quá nhanh', 'quá nhiều', 'quá tải', 'dồn', 'ít hướng dẫn', 'ít tương tác',
    'không hoạt động', 'cần cập nhật', 'cần cải thiện',
)
_POSITIVE = (
    'tốt', 'hay', 'dễ', 'dễ hiểu', 'thích', 'nhiệt tình', 'tận tâm', 'hài lòng', 'tích cực',
    'rõ ràng', 'hữu ích', 'hợp lý', 'đầy đủ', 'cập nhật', 'ổn định', 'thân thiện', 'vui',
    'yên tĩnh', 'mới', 'hiểu bài',
)
# Từ phủ định đảo cực của từ cảm xúc đứng sau nó (tối đa 3 từ).
_NEGATORS = ('không', 'chưa', 'chẳng', 'chả')
_LEXICON = {tuple(w.split()): -1 for w in _NEGATIVE}
_LEXICON.update({tuple(w.split()): 1 for w in _POSITIVE})
_MAX_PHRASE = max(len(k) for k in _LEXICON)


def _normalize(text):
    """Gộp dấu tiếng Việt về một dạng (NFC) và viết thường."""
    return unicodedata.normalize('NFC', str(text)).lower()

def _has_word(text, phrase):
    """Khớp nguyên từ: 'cô' không khớp 'công'."""
    return re.search(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', text) is not None

def _match(words, i):
    """Cụm dài nhất trong từ điển bắt đầu tại vị trí i, trả về (độ dài, cực)."""
    for n in range(_MAX_PHRASE, 0, -1):
        key = tuple(words[i:i + n])
        if len(key) == n and key in _LEXICON:
            return n, _LEXICON[key]
    return 0, 0

def _detect_sentiment(text):
    score = 0
    # Phủ định không được lan qua dấu câu hoặc chữ 'nhưng'.
    for clause in re.split(r'[.,;!?]|\bnhưng\b', _normalize(text)):
        words = re.findall(r'\w+', clause)
        i = 0
        while i < len(words):
            n, polarity = _match(words, i)
            if not n:
                i += 1
                continue
            # 'hay trễ', 'hay quên': 'hay' nghĩa là 'thường', không phải lời khen.
            if words[i] == 'hay' and any(_match(words, j)[1] < 0 for j in range(i + 1, min(i + 4, len(words)))):
                i += 1
                continue
            if any(w in _NEGATORS for w in words[max(i - 3, 0):i]):
                polarity = -polarity
            score += polarity
            i += n
    return 'positive' if score > 0 else 'negative' if score < 0 else 'neutral'

def _classify_by_rules(text, rules):
    lowered = _normalize(text)
    scores = {topic: sum(_has_word(lowered, w) for w in words) for topic, words in rules.items()}
    topic = max(scores, key=scores.get) if max(scores.values()) else 'other'
    return [_detect_sentiment(lowered), topic]

def classify_local(text):
    """Phân loại offline trả về [sentiment, topic] theo bộ nhãn UIT-VSFC cũ."""
    return _classify_by_rules(text, _TOPIC_RULES)

def classify_local_base44(text):
    """Phân loại offline trả về [sentiment, topic] theo 6 chủ đề EduThinks."""
    return _classify_by_rules(text, _BASE44_TOPIC_RULES)


def classify_one(text, schema='base44'):
    """Phân loại một ý kiến: thử mọi provider AI đã cấu hình (Anthropic/Gemini/Groq/Ollama), fallback offline."""
    if AI_API_CONFIGURED or ollama_available():
        try:
            pair = classify_llm([text], schema=schema)[0]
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


_CAPITAL = r'[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ]'
_SELF_NAME = re.compile(
    r'((?i:\b(?:em|mình|tôi) (?:tên )?là |\btên (?:của )?(?:em|mình|tôi) là ))'
    r'(?:' + _CAPITAL + r'\w*)(?: ' + _CAPITAL + r'\w*)+')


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
    # Họ tên khi tự giới thiệu ("em tên là Nguyễn Văn A"). Không bắt được mọi cách viết tên.
    result, names = _SELF_NAME.subn(lambda m: m.group(1) + '[họ tên đã ẩn]', unicodedata.normalize('NFC', result))
    if names:
        redactions.append({'type': 'name', 'count': names, 'replacement': '[họ tên đã ẩn]'})
    total = sum(r['count'] for r in redactions)
    return result, redactions, total


def check_sensitive(text):
    """Có thông tin nhạy cảm hay không, dùng cùng bộ quy tắc với phần ẩn danh."""
    return anonymize_text(text)[2] > 0


_VI_ABBREV = {
    'gv': 'giảng viên',
    'sv': 'sinh viên',
    'ko': 'không',
    'kh': 'không',
    'k': 'không',
    'dc': 'được',
    'đc': 'được',
    'bt': 'bài tập',
    'kt': 'kiểm tra',
    'csvc': 'cơ sở vật chất',
    'ctđt': 'chương trình đào tạo',
    'ctdt': 'chương trình đào tạo',
    'mng': 'mọi người',
    'mk': 'mình',
    'vs': 'với',
    'ntn': 'như thế nào',
    't': 'tôi',
    'e': 'em',
    'j': 'gì',
    'r': 'rồi',
    'wa': 'quá',
}
_ABBREV_RE = re.compile(
    r'(?<![\wÀ-ỹ])(' + '|'.join(sorted(_VI_ABBREV.keys(), key=len, reverse=True)) + r')(?![\wÀ-ỹ])',
    flags=re.I,
)


def normalize_vi_text(text):
    """Chuẩn hóa Unicode NFC, khoảng trắng và các từ viết tắt/từ lóng tiếng Việt phổ biến."""
    s = unicodedata.normalize('NFC', str(text or ''))
    s = ' '.join(s.split())
    s = _ABBREV_RE.sub(lambda m: _VI_ABBREV[m.group(1).lower()], s)
    return s

