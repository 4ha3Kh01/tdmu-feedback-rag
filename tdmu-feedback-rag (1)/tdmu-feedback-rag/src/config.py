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
CHROMA_DIR = os.getenv('CHROMA_DIR', str(ROOT / 'chroma_db'))
API_KEY = os.getenv('ANTHROPIC_API_KEY', '')
LLM_MODEL = os.getenv('LLM_MODEL', 'claude-3-5-haiku-latest')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-2.0-flash')
GROQ_API_KEY = os.getenv('GROQ_API_KEY', '')
GROQ_MODEL = os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile')
OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434')
OLLAMA_MODEL = os.getenv('OLLAMA_MODEL', 'qwen2.5:7b')
AI_API_CONFIGURED = bool(API_KEY or GEMINI_API_KEY or GROQ_API_KEY)


def ollama_available():
    """Kiểm tra nếu dịch vụ Ollama local đang hoạt động."""
    from urllib.request import urlopen

    try:
        with urlopen(OLLAMA_URL.rstrip('/') + '/api/tags', timeout=1):
            return True
    except Exception:
        return False
# Dưới ngưỡng này thì từ chối trả lời. Với embedder khác 'hash' cần tự hiệu chỉnh (xem README).
MIN_SCORE = float(os.getenv('MIN_SCORE', '0.15' if EMBEDDER == 'hash' else '0'))

TOPICS = ['lecturer', 'training_program', 'facility', 'other']
SENTS = ['negative', 'neutral', 'positive']


def data_csv():
    """File ý kiến dùng để nạp kho: feedback.csv (thật) nếu có, không thì sample.csv."""
    folder = ROOT / 'data' / 'processed'
    return folder / 'feedback.csv' if (folder / 'feedback.csv').exists() else folder / 'sample.csv'
