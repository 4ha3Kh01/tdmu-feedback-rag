"""Phân tích ý kiến nâng cao: trích xuất từ khóa, gom nhóm ý kiến tương tự, xu hướng theo học kỳ."""
from collections import Counter, defaultdict
import re

from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer

_VI_STOPWORDS = {
    'và', 'của', 'là', 'có', 'không', 'rất', 'cũng', 'nhưng', 'nên', 'được', 'trong', 'cho',
    'với', 'một', 'những', 'các', 'này', 'đó', 'thì', 'mà', 'để', 'về', 'khi', 'hay', 'hoặc',
    'từ', 'đến', 'lại', 'còn', 'đã', 'đang', 'sẽ', 'nhiều', 'ít', 'hơn', 'nhất', 'quá', 'hơi',
    'bị', 'do', 'vì', 'nếu', 'như', 'vẫn', 'chưa', 'cần', 'muốn', 'em', 'mình', 'tôi', 'bạn',
    'sinh', 'viên', 'đã', 'rồi', 'ra', 'vào', 'lên', 'xuống', 'đi', 'làm', 'học', 'phần', 'môn',
    'bài', 'cô', 'thầy', 'giảng', 'viên', 'trường', 'lớp', 'nhà', 'người', 'rằng', 'tuy', 'chỉ',
}
_TOKEN_RE = re.compile(r'[a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]{2,}', re.I)


def extract_keywords(rows, top_n=15):
    """Trích xuất từ khóa nổi bật (unigram & bigram) bằng tần suất có lọc stopword."""
    unigrams = Counter()
    bigrams = Counter()
    for r in rows:
        text = (r.get('text') or '').lower()
        tokens = [t for t in _TOKEN_RE.findall(text) if t not in _VI_STOPWORDS]
        unigrams.update(tokens)
        for i in range(len(tokens) - 1):
            bigrams[f'{tokens[i]} {tokens[i + 1]}'] += 1

    # Ưu tiên cụm 2 từ xuất hiện >= 2 lần, bổ sung unigram phổ biến.
    combined = []
    for phrase, cnt in bigrams.most_common(top_n):
        if cnt >= 2:
            combined.append({'keyword': phrase, 'count': cnt})
    used = {item['keyword'] for item in combined}
    for word, cnt in unigrams.most_common(top_n * 2):
        if word not in used:
            combined.append({'keyword': word, 'count': cnt})
        if len(combined) >= top_n:
            break
    combined.sort(key=lambda x: x['count'], reverse=True)
    return combined[:top_n]


def cluster_feedback(rows, n_clusters=5):
    """Gom nhóm ý kiến tương tự bằng TF-IDF + KMeans."""
    texts = [(r.get('text') or '').strip() for r in rows]
    valid = [(r, t) for r, t in zip(rows, texts) if len(t) >= 5]
    if len(valid) < 3:
        return []
    k = max(2, min(n_clusters, len(valid) // 3 or 2, 8))
    vec = TfidfVectorizer(max_features=1000, ngram_range=(1, 2), min_df=1)
    mat = vec.fit_transform([t for _, t in valid])
    km = KMeans(n_clusters=k, n_init=10, random_state=42)
    labels = km.fit_predict(mat)
    terms = vec.get_feature_names_out()

    groups = defaultdict(list)
    for (r, _), lbl in zip(valid, labels):
        groups[int(lbl)].append(r)

    result = []
    order_centers = km.cluster_centers_.argsort()[:, ::-1]
    for cid in sorted(groups.keys(), key=lambda c: len(groups[c]), reverse=True):
        items = groups[cid]
        top_terms = [str(terms[idx]) for idx in order_centers[cid][:4] if terms[idx] not in _VI_STOPWORDS][:3]
        if not top_terms:
            top_terms = [str(terms[idx]) for idx in order_centers[cid][:3]]
        sent_counts = Counter(r.get('sentiment', 'neutral') for r in items)
        result.append({
            'cluster_id': cid,
            'label': ', '.join(top_terms),
            'count': len(items),
            'sentiment': {
                'positive': sent_counts.get('positive', 0),
                'neutral': sent_counts.get('neutral', 0),
                'negative': sent_counts.get('negative', 0),
            },
            'samples': [{'id': r.get('id', ''), 'text': (r.get('text') or '')[:180]} for r in items[:2]],
        })
    return result


def semester_trends(rows):
    """Tổng hợp số lượng và tỷ lệ cảm xúc theo học kỳ (hoặc 'Chưa gán học kỳ')."""
    buckets = defaultdict(lambda: {'positive': 0, 'neutral': 0, 'negative': 0})
    for r in rows:
        sem = (r.get('semester') or '').strip() or 'Chưa gán học kỳ'
        sent = r.get('sentiment', 'neutral')
        if sent in buckets[sem]:
            buckets[sem][sent] += 1
        else:
            buckets[sem]['neutral'] += 1

    trends = []
    for sem in sorted(buckets.keys()):
        c = buckets[sem]
        total = c['positive'] + c['neutral'] + c['negative']
        trends.append({
            'semester': sem,
            'total': total,
            **c,
            'positive_pct': round(c['positive'] * 100 / total, 1) if total else 0.0,
            'negative_pct': round(c['negative'] * 100 / total, 1) if total else 0.0,
        })
    return trends
