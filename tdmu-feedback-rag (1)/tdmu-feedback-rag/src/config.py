import os
import sys
from pathlib import Path
from dotenv import load_dotenv

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        try:
            stream.reconfigure(encoding='utf-8')
        except (AttributeError, OSError):
            pass

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent

EMBEDDER = os.getenv('EMBEDDER', 'hash')          # hash | e5 | bge | minilm
TOP_K = int(os.getenv('TOP_K', '5'))
CANDIDATE_POOL = int(os.getenv('CANDIDATE_POOL', '20'))
CHUNK_SIZE = int(os.getenv('CHUNK_SIZE', '500'))
CHUNK_OVERLAP = int(os.getenv('CHUNK_OVERLAP', '80'))
RERANK_STRATEGY = os.getenv('RERANK_STRATEGY', 'keyword')
CONTEXT_CHAR_LIMIT = int(os.getenv('CONTEXT_CHAR_LIMIT', '6000'))
CHROMA_DIR = os.getenv('CHROMA_DIR', str(ROOT / 'chroma_db'))
HOST = os.getenv('HOST', '127.0.0.1')
PORT = int(os.getenv('PORT', '5000'))

BASE44_APP_ID = os.getenv('BASE44_APP_ID', '6ae0428c52fbcc881dc2acbc').strip()
BASE44_APP_URL = os.getenv('BASE44_APP_URL', 'https://smart-edu-insights.base44.app').strip().rstrip('/')
_DEFAULT_CORS = ','.join([
    BASE44_APP_URL,
    'http://127.0.0.1:5000',
    'http://localhost:5000',
    'http://127.0.0.1:5173',
    'http://localhost:5173',
])
CORS_ORIGINS = [
    origin.strip().rstrip('/')
    for origin in os.getenv('CORS_ORIGINS', _DEFAULT_CORS).split(',')
    if origin.strip()
]

API_KEY = os.getenv('ANTHROPIC_API_KEY', '')
LLM_MODEL = os.getenv('LLM_MODEL', 'claude-3-5-haiku-latest')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-2.0-flash')
GROQ_API_KEY = os.getenv('GROQ_API_KEY', '')
GROQ_MODEL = os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile')
OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434')
OLLAMA_MODEL = os.getenv('OLLAMA_MODEL', 'qwen2.5:7b')
OLLAMA_TIMEOUT = int(os.getenv('OLLAMA_TIMEOUT', '30'))
AI_API_CONFIGURED = bool(API_KEY or GEMINI_API_KEY or GROQ_API_KEY)


def ollama_available():
    """Kiểm tra nếu dịch vụ Ollama local đang hoạt động."""
    from urllib.request import urlopen

    try:
        with urlopen(OLLAMA_URL.rstrip('/') + '/api/tags', timeout=1):
            return True
    except Exception:
        return False


def active_llm_model():
    """Trả về tên model LLM đang được ưu tiên cấu hình."""
    if API_KEY:
        return LLM_MODEL
    if GEMINI_API_KEY:
        return GEMINI_MODEL
    if GROQ_API_KEY:
        return GROQ_MODEL
    if ollama_available():
        return OLLAMA_MODEL
    return None


def ai_configured():
    return bool(API_KEY or GEMINI_API_KEY or GROQ_API_KEY or ollama_available())


def provider_statuses():
    """Trả về trạng thái các provider tương thích với giao diện AiStatusPanel của Base44."""
    ollama_ok = ollama_available()
    return [
        {
            'key': 'anthropic',
            'name': 'Anthropic Claude',
            'status': 'configured' if API_KEY else 'disconnected',
            'detail': f'Model: {LLM_MODEL}' if API_KEY else 'Chưa đặt ANTHROPIC_API_KEY trong .env.',
        },
        {
            'key': 'gemini',
            'name': 'Google Gemini',
            'status': 'configured' if GEMINI_API_KEY else 'disconnected',
            'detail': f'Model: {GEMINI_MODEL}' if GEMINI_API_KEY else 'Chưa đặt GEMINI_API_KEY trong .env.',
        },
        {
            'key': 'groq',
            'name': 'Groq LLM',
            'status': 'configured' if GROQ_API_KEY else 'disconnected',
            'detail': f'Model: {GROQ_MODEL}' if GROQ_API_KEY else 'Chưa đặt GROQ_API_KEY trong .env.',
        },
        {
            'key': 'ollama',
            'name': 'Ollama (local)',
            'status': 'connected' if ollama_ok else 'disconnected',
            'detail': f'Đang chạy tại {OLLAMA_URL} · model {OLLAMA_MODEL}' if ollama_ok
            else f'Chưa kết nối tới {OLLAMA_URL}.',
        },
        {
            'key': 'embedder',
            'name': 'Bộ nhúng vector (Embedder)',
            'status': 'connected' if EMBEDDER != 'hash' else 'configured',
            'detail': f'Đang dùng EMBEDDER={EMBEDDER}'
            + (' (so khớp từ khóa băm offline)' if EMBEDDER == 'hash' else ' (dense vector embeddings)'),
        },
    ]


# Dưới ngưỡng này thì từ chối trả lời. Với embedder khác 'hash' cần tự hiệu chỉnh (xem README).
MIN_SCORE = float(os.getenv('MIN_SCORE', '0.15' if EMBEDDER == 'hash' else '0'))

# Nhãn UIT-VSFC cũ (giữ để tương thích test/eval và dữ liệu hiện có).
TOPICS = ['lecturer', 'training_program', 'facility', 'other']
SENTS = ['negative', 'neutral', 'positive']

# Lược đồ đồng bộ với https://smart-edu-insights.base44.app/ (EduThinks).
BASE44_TOPICS = [
    'course_content',
    'teaching_method',
    'learning_materials',
    'assessment',
    'facilities',
    'other',
]
ALL_TOPICS = list(dict.fromkeys(BASE44_TOPICS + TOPICS))

TOPIC_LABELS = {
    'course_content': 'Nội dung học phần',
    'teaching_method': 'Phương pháp giảng dạy',
    'learning_materials': 'Học liệu',
    'assessment': 'Kiểm tra đánh giá',
    'facilities': 'Cơ sở vật chất',
    'lecturer': 'Giảng viên',
    'training_program': 'Chương trình đào tạo',
    'facility': 'Cơ sở vật chất',
    'other': 'Khác',
}
SENTIMENT_LABELS = {
    'positive': 'Tích cực',
    'neutral': 'Trung lập',
    'negative': 'Tiêu cực',
}
SOURCES = [
    'end_of_course_survey',
    'mid_term_survey',
    'open_comment',
    'interview',
    'imported_file',
    'other',
]
SOURCE_LABELS = {
    'end_of_course_survey': 'Khảo sát cuối học phần',
    'mid_term_survey': 'Khảo sát giữa kỳ',
    'open_comment': 'Ý kiến mở',
    'interview': 'Phỏng vấn',
    'imported_file': 'Tệp nhập ngoài',
    'other': 'Khác',
}
VERIFICATION_STATUSES = ['unverified', 'verified', 'corrected', 'flagged']
VERIFICATION_LABELS = {
    'unverified': 'Chưa xác minh',
    'verified': 'Đã xác minh',
    'corrected': 'Đã sửa nhãn',
    'flagged': 'Cần xem lại',
}
DATA_ORIGINS = ['real', 'imported', 'demo']
ORIGIN_LABELS = {
    'real': 'Dữ liệu thật',
    'imported': 'Dữ liệu nhập vào',
    'demo': 'Dữ liệu demo',
}
BASE44_CSV_COLUMNS = [
    'feedback_id',
    'content',
    'course_id',
    'course_name',
    'semester',
    'created_at',
    'source',
    'sentiment',
    'topic',
    'aspect',
    'anonymized',
]

LEGACY_TO_BASE44_TOPIC = {
    'lecturer': 'teaching_method',
    'training_program': 'course_content',
    'facility': 'facilities',
    'other': 'other',
}
BASE44_TO_LEGACY_TOPICS = {
    'teaching_method': ['teaching_method', 'lecturer'],
    'course_content': ['course_content', 'training_program'],
    'facilities': ['facilities', 'facility'],
    'lecturer': ['lecturer', 'teaching_method'],
    'training_program': ['training_program', 'course_content'],
    'facility': ['facility', 'facilities'],
    'learning_materials': ['learning_materials'],
    'assessment': ['assessment'],
    'other': ['other'],
}


def to_base44_topic(topic):
    """Ánh xạ nhãn chủ đề cũ (UIT-VSFC) sang 6 chủ đề của smart-edu-insights.base44.app."""
    if not topic:
        return 'other'
    return LEGACY_TO_BASE44_TOPIC.get(topic, topic if topic in BASE44_TOPICS else 'other')


def topic_equivalents(topic):
    """Trả về danh sách chủ đề tương đương để truy vấn xuyên suốt cả dữ liệu cũ và dữ liệu Base44."""
    if not topic:
        return []
    return BASE44_TO_LEGACY_TOPICS.get(topic, [topic])


def data_csv():
    """File ý kiến dùng để nạp kho: feedback.csv (thật) nếu có, không thì sample.csv."""
    folder = ROOT / 'data' / 'processed'
    return folder / 'feedback.csv' if (folder / 'feedback.csv').exists() else folder / 'sample.csv'
