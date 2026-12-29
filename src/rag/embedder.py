from src.config import EMBEDDER

# key: (tên model, tiền tố cho câu hỏi, tiền tố cho tài liệu)
MODELS = {
    'e5': ('intfloat/multilingual-e5-base', 'query: ', 'passage: '),
    'bge': ('BAAI/bge-m3', '', ''),
    'minilm': ('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', '', ''),
}
_models = {}


def embed(texts, kind='passage', name=None):
    """Trả về danh sách vector. kind = 'query' (câu hỏi) hoặc 'passage' (ý kiến)."""
    name = name or EMBEDDER
    if name == 'hash':          # mặc định: nhẹ, offline, không cần tải model
        from sklearn.feature_extraction.text import HashingVectorizer
        h = HashingVectorizer(n_features=2048, ngram_range=(1, 2), alternate_sign=False)
        return h.transform(texts).toarray().tolist()
    model_name, query_prefix, passage_prefix = MODELS[name]
    if name not in _models:
        from sentence_transformers import SentenceTransformer
        _models[name] = SentenceTransformer(model_name)
    prefix = query_prefix if kind == 'query' else passage_prefix
    return _models[name].encode([prefix + t for t in texts], normalize_embeddings=True).tolist()
