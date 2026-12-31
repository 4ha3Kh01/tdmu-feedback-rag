import csv
import hmac
import io
import logging
import os
import uuid
from collections import Counter
from functools import wraps
from werkzeug.middleware.proxy_fix import ProxyFix

from flask import Flask, Response, jsonify, request

from src import database
from src.config import (
    ALL_TOPICS,
    BASE44_APP_ID,
    BASE44_APP_URL,
    BASE44_CSV_COLUMNS,
    BASE44_TOPICS,
    CANDIDATE_POOL,
    CONTEXT_CHAR_LIMIT,
    CORS_ORIGINS,
    DATA_ORIGINS,
    EMBEDDER,
    HOST,
    ORIGIN_LABELS,
    PORT,
    ROOT,
    SENTIMENT_LABELS,
    SENTS,
    SOURCE_LABELS,
    SOURCES,
    TOP_K,
    TOPIC_LABELS,
    TOPICS,
    VERIFICATION_LABELS,
    VERIFICATION_STATUSES,
    active_llm_model,
    ai_configured,
    provider_statuses,
    to_base44_topic,
    topic_equivalents,
)
from src.rag import generator, store
from src.sentiment.classify import anonymize_text, check_sensitive, classify_one, classify_local_base44

app = Flask(__name__, static_folder=str(ROOT / 'web'), static_url_path='')
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)
MAX_LEN = 500          # số ký tự tối đa của một câu hỏi hoặc một ý kiến
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
database.init_db()
store.sync_database()
if store.count():      # chạy thử một truy vấn lúc khởi động để câu hỏi đầu tiên không bị chậm
    store.search('khởi động', 1)

_BASE44_TEMPLATE_ROWS = [
    [
        'FB-9001',
        'Nội dung phản hồi đã ẩn danh, ví dụ: em thấy phần bài tập thực hành rất hữu ích',
        'CS301',
        'Hệ quản trị CSDL',
        'HK1 2025-2026',
        '2026-01-12',
        'end_of_course_survey',
        'positive',
        'teaching_method',
        'practice',
        'yes',
    ],
    [
        'FB-9002',
        'Mong giảng viên bổ sung ví dụ có lời giải cho phần JOIN',
        'CS301',
        'Hệ quản trị CSDL',
        'HK1 2025-2026',
        '2026-01-11',
        'open_comment',
        'negative',
        'learning_materials',
        'examples',
        'yes',
    ],
    [
        'FB-9003',
        '',
        '',
        '',
        '',
        '2026-01-10',
        'mid_term_survey',
        'neutral',
        'course_content',
        '',
        'yes',
    ],
]


def _allowed_origin(origin):
    if not origin:
        return None
    normalized = origin.rstrip('/')
    if '*' in CORS_ORIGINS:
        return origin
    if normalized in CORS_ORIGINS:
        return normalized
    return None


@app.before_request
def handle_preflight():
    if request.method == 'OPTIONS' and request.path.startswith('/api/'):
        return Response(status=204)


_STRING_FIELDS = (
    'question', 'query', 'text', 'content', 'topic', 'sentiment', 'course_id', 'course_name', 'semester',
    'aspect', 'source', 'feedback_id', 'id', 'title', 'mode', 'status', 'rating', 'message_id',
    'conversation_id', 'study_style', 'department', 'description', 'csv', 'data_origin', 'verification_status',
)


@app.before_request
def check_input():
    if not request.path.startswith('/api/') or request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None
    origin = (request.headers.get('Origin') or '').rstrip('/')
    if origin and origin != request.host_url.rstrip('/') and not _allowed_origin(origin):
        return bad('Nguồn gọi không được phép', 403)
    body = request.get_json(silent=True)
    if body is None:
        return None
    if not isinstance(body, dict):
        return bad('Dữ liệu gửi lên phải là một đối tượng JSON')
    filters = body.get('filters') if isinstance(body.get('filters'), dict) else {}
    for source in (body, filters):
        for key in _STRING_FIELDS:
            if source.get(key) is not None and not isinstance(source[key], str):
                return bad('Trường ' + key + ' phải là chuỗi')
    return None


@app.after_request
def secure(resp):
    """Headers bảo mật cùng CORS theo danh sách CORS_ORIGINS cấu hình sẵn."""
    if not request.path.startswith('/api/'):
        resp.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data:; "
            "base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'; connect-src 'self' " + BASE44_APP_URL
        )
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Referrer-Policy'] = 'no-referrer'

    origin = request.headers.get('Origin')
    allowed = _allowed_origin(origin)
    if allowed and request.path.startswith('/api/'):
        resp.headers['Access-Control-Allow-Origin'] = allowed
        resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, PATCH, DELETE, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Admin-Token'
        resp.headers['Access-Control-Max-Age'] = '600'
        if allowed != '*':
            resp.headers['Vary'] = 'Origin'
    return resp


def bad(msg, code=400):
    return jsonify({'error': msg}), code


def mutation_allowed():
    token = os.getenv('ADMIN_TOKEN', '').strip()
    if not token:
        return True
    header_token = request.headers.get('X-Admin-Token') or ''
    auth_header = request.headers.get('Authorization') or ''
    bearer = auth_header[7:].strip() if auth_header.lower().startswith('bearer ') else ''
    return any(hmac.compare_digest(value.encode(), token.encode()) for value in (header_token, bearer))


def admin_only(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not mutation_allowed():
            return bad('Cần mã quản trị để thực hiện thao tác này', 403)
        return view(*args, **kwargs)
    return wrapper


def _public_feedback(row, include_base44_topic=True):
    item = {
        'id': row['id'],
        'feedback_id': row['id'],
        'text': row['text'],
        'content': row['text'],
        'topic': row['topic'],
        'sentiment': row['sentiment'],
        'source': row.get('source', 'unknown'),
        'course_id': row.get('course_id', ''),
        'course_name': row.get('course_name', ''),
        'semester': row.get('semester', ''),
        'aspect': row.get('aspect', ''),
        'anonymized': row.get('anonymized', 'yes'),
        'verification_status': row.get('verification_status', 'unverified'),
        'data_origin': row.get('data_origin', 'real'),
        'created_at': row.get('created_at', ''),
        'updated_at': row.get('updated_at', ''),
    }
    if include_base44_topic:
        item['topic_base44'] = to_base44_topic(row['topic'])
    return item


def _merged_feedbacks():
    """Hợp nhất dữ liệu đầy đủ từ SQLite và kho vector ChromaDB."""
    db_rows = {r['id']: r for r in database.all_feedbacks()}
    r = store._coll().get(include=['documents', 'metadatas'])
    out = []
    for i, d, m in zip(r['ids'], r['documents'], r['metadatas']):
        base = db_rows.get(i, {})
        row = {
            **base,
            'id': i,
            'text': d,
            'topic': m['topic'],
            'sentiment': m['sentiment'],
            'source': m.get('source') or base.get('source', 'unknown'),
            'course_id': m.get('course_id') or base.get('course_id', ''),
            'course_name': m.get('course_name') or base.get('course_name', ''),
            'semester': m.get('semester') or base.get('semester', ''),
            'aspect': m.get('aspect') or base.get('aspect', ''),
            'anonymized': m.get('anonymized') or base.get('anonymized', 'yes'),
            'verification_status': m.get('verification_status') or base.get('verification_status', 'unverified'),
            'data_origin': m.get('data_origin') or base.get('data_origin', 'real'),
        }
        out.append(_public_feedback(row))
    return out


@app.get('/')
def home():
    return app.send_static_file('index.html')


@app.get('/api/v1/health')
def health():
    return jsonify({
        'status': 'ok',
        'docs_count': store.count(),
        'embedder': EMBEDDER,
        'ai': ai_configured(),
        'llm_model': active_llm_model(),
        'base44_app_url': BASE44_APP_URL,
        'base44_app_id': BASE44_APP_ID,
        'schema_version': 'eduthinks-v1',
    })


@app.get('/api/v1/system/status')
def system_status():
    """Trạng thái hệ thống, dịch vụ AI và cấu hình RAG hiện hành."""
    indexed = store.count()
    db_total = len(database.all_feedbacks())
    return jsonify({
        'retrieval': {
            'dense_embeddings': EMBEDDER != 'hash',
            'label': (
                f'Dense Vector ({EMBEDDER}) + Keyword Rerank'
                if EMBEDDER != 'hash'
                else 'Hashing Vectorizer (2048-dim offline) + Keyword Rerank'
            ),
            'note': (
                'Đang dùng dense embeddings ngữ nghĩa.'
                if EMBEDDER != 'hash'
                else 'Mặc định chạy offline bằng HashingVectorizer (không cần tải model). '
                     'Đặt EMBEDDER=e5, bge hoặc minilm trong .env để dùng nhúng vector ngữ nghĩa.'
            ),
        },
        'services': provider_statuses(),
        'index': {
            'documents': indexed,
            'chunks': indexed,
            'indexedFeedback': indexed,
            'pendingFeedback': max(db_total - indexed, 0),
            'lastIndexedAt': None,
            'lastError': None,
        },
        'config': {
            'chunk_size': None,      # mỗi ý kiến là một đoạn, không chia nhỏ
            'chunk_overlap': None,
            'top_k': TOP_K,
            'candidate_pool': CANDIDATE_POOL,
            'rerank_strategy': 'keyword',
            'llm_model': active_llm_model() or 'offline-fallback',
            'context_char_limit': CONTEXT_CHAR_LIMIT,
            'embedder': EMBEDDER,
        },
        'integration': {
            'base44_app_url': BASE44_APP_URL,
            'base44_app_id': BASE44_APP_ID,
            'cors_origins': CORS_ORIGINS,
        },
    })


@app.get('/api/v1/schema')
def schema_info():
    """Trả về từ điển nhãn và lược đồ chuẩn EduThinks."""
    return jsonify({
        'topics': BASE44_TOPICS,
        'legacy_topics': TOPICS,
        'topic_labels': TOPIC_LABELS,
        'sentiments': SENTS,
        'sentiment_labels': SENTIMENT_LABELS,
        'sources': SOURCES,
        'source_labels': SOURCE_LABELS,
        'verification_statuses': VERIFICATION_STATUSES,
        'verification_labels': VERIFICATION_LABELS,
        'data_origins': DATA_ORIGINS,
        'origin_labels': ORIGIN_LABELS,
        'csv_columns': BASE44_CSV_COLUMNS,
    })


@app.get('/api/v1/analytics/summary')
def summary():
    topic = request.args.get('topic') or None
    course_id = request.args.get('course_id') or None
    semester = request.args.get('semester') or None
    source = request.args.get('source') or None
    if topic and topic not in ALL_TOPICS:
        return bad('Chủ đề không hợp lệ')

    metas = store.all_metadata(topic=topic, course_id=course_id, semester=semester, source=source)
    pairs_raw = Counter((m['topic'], m['sentiment']) for m in metas)
    pairs_b44 = Counter((to_base44_topic(m['topic']), m['sentiment']) for m in metas)

    by_topic_b44 = [
        {'topic': t, 'label': TOPIC_LABELS.get(t, t), **{s: pairs_b44[(t, s)] for s in SENTS}}
        for t in BASE44_TOPICS
        if not topic or t == to_base44_topic(topic)
    ]
    by_topic_legacy = [
        {'topic': t, 'label': TOPIC_LABELS.get(t, t), **{s: pairs_raw[(t, s)] for s in SENTS}}
        for t in TOPICS
        if not topic or t in topic_equivalents(topic)
    ]
    total = len(metas)
    out = {
        'total': total,
        'sentiment': {s: sum(1 for m in metas if m['sentiment'] == s) for s in SENTS},
        'by_topic': by_topic_b44,
        'by_topic_legacy': by_topic_legacy,
        'courses': sorted({m.get('course_id', '') for m in metas if m.get('course_id')}),
        'semesters': sorted({m.get('semester', '') for m in metas if m.get('semester')}),
    }
    if request.args.get('insights'):
        try:
            out['insights'] = generator.insights(topic, course_id=course_id, semester=semester)
        except Exception:
            logging.exception('Error generating insights')
            return bad('AI chưa trả lời được lúc này, bạn thử lại sau nhé.', 502)
    return jsonify(out)


@app.get('/api/v1/analytics/insights-extra')
def analytics_extra():
    """Trích xuất từ khóa nổi bật, nhóm ý kiến tương tự và xu hướng theo học kỳ."""
    from src.analytics import extract_keywords, cluster_feedback, semester_trends
    topic = request.args.get('topic') or None
    course_id = request.args.get('course_id') or None
    semester = request.args.get('semester') or None
    if topic and topic not in ALL_TOPICS:
        return bad('Chủ đề không hợp lệ')
    rows = database.all_feedbacks()
    if topic:
        equiv = set(topic_equivalents(topic))
        rows = [r for r in rows if r.get('topic') in equiv or to_base44_topic(r.get('topic')) == topic]
    if course_id:
        rows = [r for r in rows if r.get('course_id') == course_id]
    if semester:
        rows = [r for r in rows if r.get('semester') == semester]
    return jsonify({
        'total': len(rows),
        'keywords': extract_keywords(rows, top_n=15),
        'clusters': cluster_feedback(rows, n_clusters=5),
        'trends': semester_trends(rows),
    })


@app.post('/api/v1/rag/query')
def rag_query():
    b = request.get_json(silent=True) or {}
    # Chấp nhận cả 'question' và 'query'
    question = (b.get('question') or b.get('query') or '').strip()
    filters = b.get('filters') if isinstance(b.get('filters'), dict) else {}
    topic = (b.get('topic') or filters.get('topic') or None)
    sentiment = (b.get('sentiment') or filters.get('sentiment') or None)
    course_id = (b.get('course_id') or filters.get('course_id') or None)
    semester = (b.get('semester') or filters.get('semester') or None)
    mode = (b.get('mode') or 'rag').strip().lower()
    if mode not in ('rag', 'baseline', 'direct'):
        return bad('mode chỉ nhận rag, baseline hoặc direct')
    if not question or len(question) > MAX_LEN:
        return bad('Câu hỏi cần có nội dung và không quá %d ký tự' % MAX_LEN)
    if (topic and topic not in ALL_TOPICS) or (sentiment and sentiment not in SENTS):
        return bad('Chủ đề hoặc cảm xúc không hợp lệ')
    try:
        top_k = min(max(int(b.get('top_k') or TOP_K), 1), 20)
    except (TypeError, ValueError):
        return bad('top_k phải là số')

    conv_id = b.get('conversation_id') or None
    history = b.get('history') if isinstance(b.get('history'), list) else None
    # Đọc hoặc ghi lịch sử đã lưu là thao tác quản trị; hỏi đáp thường vẫn công khai.
    if (conv_id or b.get('save_conversation')) and not mutation_allowed():
        return bad('Cần mã quản trị để dùng lịch sử hội thoại', 403)
    if conv_id:
        conv = database.get_conversation(conv_id)
        if conv and history is None:
            history = [{'role': m['role'], 'content': m['content']} for m in conv['messages']]

    try:
        result = generator.answer(
            question,
            topic=topic,
            sentiment=sentiment,
            top_k=top_k,
            overview=bool(b.get('overview')),
            history=history,
            course_id=course_id,
            semester=semester,
            mode=mode,
        )
    except Exception:
        logging.exception('Error in rag_query')
        return bad('AI chưa trả lời được lúc này, bạn thử lại sau nhé.', 502)

    if conv_id or b.get('save_conversation'):
        if not conv_id or not database.get_conversation(conv_id):
            conv = database.create_conversation(
                title=anonymize_text(question)[0][:80],
                course_id=course_id or '',
                mode=mode,
                conv_id=conv_id,
            )
            conv_id = conv['id']
        safe_q, _, _ = anonymize_text(question)
        database.add_message(conv_id, 'user', safe_q)
        msg_id = database.add_message(
            conv_id, 'assistant', result['answer'],
            citations=result.get('citations'), refused=result.get('refused', False),
        )
        result['conversation_id'] = conv_id
        result['message_id'] = msg_id

    return jsonify(result)


@app.post('/api/v1/rag/rate')
def rate_rag_message():
    b = request.get_json(silent=True) or {}
    message_id = (b.get('message_id') or '').strip()
    rating = (b.get('rating') or '').strip()
    if not message_id or rating not in ('up', 'down', 'helpful', 'unhelpful'):
        return bad('Thiếu message_id hoặc rating không hợp lệ (up/down/helpful/unhelpful)')
    if not database.rate_message(message_id, rating):
        return bad('Không tìm thấy tin nhắn', 404)
    return jsonify({'message_id': message_id, 'rating': rating, 'status': 'saved'})


@app.get('/api/v1/conversations')
@admin_only
def list_conversations():
    return jsonify({'conversations': database.list_conversations()})


@app.post('/api/v1/conversations')
@admin_only
def create_conversation():
    b = request.get_json(silent=True) or {}
    conv = database.create_conversation(
        title=anonymize_text((b.get('title') or 'Cuộc trò chuyện mới').strip())[0],
        course_id=(b.get('course_id') or '').strip(),
        mode=(b.get('mode') or 'rag').strip(),
    )
    return jsonify(conv), 201


@app.get('/api/v1/conversations/<conv_id>')
@admin_only
def get_conversation(conv_id):
    conv = database.get_conversation(conv_id)
    if not conv:
        return bad('Không tìm thấy cuộc trò chuyện', 404)
    return jsonify(conv)


@app.delete('/api/v1/conversations/<conv_id>')
@admin_only
def delete_conversation(conv_id):
    if not database.delete_conversation(conv_id):
        return bad('Không tìm thấy cuộc trò chuyện', 404)
    return jsonify({'id': conv_id, 'status': 'deleted'})


@app.post('/api/v1/recommendations')
def recommendations():
    b = request.get_json(silent=True) or {}
    topic = b.get('topic') or None
    course_id = (b.get('course_id') or '').strip() or None
    course_name = (b.get('course_name') or '').strip() or None
    study_style = (b.get('study_style') or '').strip() or None
    if topic and topic not in ALL_TOPICS:
        return bad('Chủ đề không hợp lệ')
    if course_id and not course_name:
        course = database.get_course(course_id)
        if course:
            course_name = course['course_name']
    try:
        res = generator.recommendation(
            topic=topic,
            course_id=course_id,
            course_name=course_name,
            study_style=study_style,
        )
    except Exception:
        logging.exception('Error generating recommendation')
        return bad('Không thể tạo khuyến nghị lúc này, vui lòng thử lại.', 502)

    if b.get('save', True) and mutation_allowed() and not res.get('refused'):
        saved = database.save_recommendation(
            res['answer'],
            citations=res.get('citations'),
            course_id=course_id or '',
            course_name=course_name or '',
            topic=topic or '',
            study_style=study_style or '',
        )
        res['id'] = saved['id']
        res['status'] = saved['status']
    return jsonify(res)


@app.get('/api/v1/recommendations')
def list_recommendations():
    return jsonify({'recommendations': database.list_recommendations()})


@app.route('/api/v1/recommendations/<rec_id>', methods=['PUT', 'PATCH'])
@admin_only
def update_recommendation(rec_id):
    b = request.get_json(silent=True) or {}
    status = (b.get('status') or '').strip()
    if status not in ('active', 'applied', 'archived', 'dismissed'):
        return bad('Trạng thái không hợp lệ (active/applied/archived/dismissed)')
    if not database.update_recommendation_status(rec_id, status):
        return bad('Không tìm thấy gợi ý', 404)
    return jsonify({'id': rec_id, 'status': status})


def _parse_score(val, required=True):
    if val is None or val == '':
        if required:
            return None, 'Các mức đánh giá phải là số từ 1 đến 5'
        return None, None
    try:
        num = int(val)
    except (TypeError, ValueError):
        return None, 'Các mức đánh giá phải là số từ 1 đến 5'
    if num not in range(1, 6):
        return None, 'Các mức đánh giá phải nằm trong thang 1 đến 5'
    return num, None


@app.post('/api/v1/survey')
def submit_survey():
    b = request.get_json(silent=True) or {}
    # Hỗ trợ cả 3 trường cũ (usefulness, ease_of_use, trust) và 5 trường EduThinks
    usefulness, err = _parse_score(b.get('usefulness') if b.get('usefulness') is not None else b.get('usefulness_score'))
    if err:
        return bad(err)
    ease_of_use, err = _parse_score(b.get('ease_of_use') if b.get('ease_of_use') is not None else b.get('usability_score'))
    if err:
        return bad(err)
    trust, err = _parse_score(b.get('trust') if b.get('trust') is not None else b.get('trust_score'))
    if err:
        return bad(err)
    evidence_clarity, err = _parse_score(b.get('evidence_clarity_score'), required=False)
    if err:
        return bad(err)
    rec_relevance, err = _parse_score(b.get('recommendation_relevance_score'), required=False)
    if err:
        return bad(err)

    comment = str(b.get('comment') if b.get('comment') is not None else (b.get('comments') or '')).strip()
    if len(comment) > 1000:
        return bad('Nhận xét không quá 1000 ký tự')
    course_id = str(b.get('course_id') or '').strip()
    survey_id = database.add_survey(
        usefulness, ease_of_use, trust, anonymize_text(comment)[0],
        evidence_clarity=evidence_clarity,
        recommendation_relevance=rec_relevance,
        course_id=course_id,
    )
    return jsonify({'id': survey_id, 'status': 'saved'}), 201


@app.get('/api/v1/survey')
@admin_only
def list_surveys():
    return jsonify({'surveys': database.survey_rows(), 'summary': database.survey_summary()})


@app.route('/api/v1/survey/<int:survey_id>', methods=['PUT', 'PATCH'])
def update_survey(survey_id):
    if not mutation_allowed():
        return bad('Cần mã quản trị để cập nhật khảo sát', 403)
    b = request.get_json(silent=True) or {}
    status = (b.get('status') or '').strip()
    if status not in ('new', 'reviewed', 'archived'):
        return bad('Trạng thái khảo sát không hợp lệ')
    if not database.update_survey_status(survey_id, status):
        return bad('Không tìm thấy phiếu khảo sát', 404)
    return jsonify({'id': survey_id, 'status': status})


@app.get('/api/v1/survey/export')
def export_survey():
    if not mutation_allowed():
        return bad('Cần mã quản trị để xuất dữ liệu khảo sát', 403)
    output = io.StringIO()
    fieldnames = [
        'id', 'usefulness', 'ease_of_use', 'trust',
        'evidence_clarity', 'recommendation_relevance',
        'course_id', 'status', 'comment', 'created_at',
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction='ignore')
    writer.writeheader()
    for row in database.survey_rows():
        writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(('=', '+', '-', '@')) else v
                         for k, v in row.items()})
    return Response(
        output.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=eduthinks-survey.csv'},
    )


@app.post('/api/v1/feedbacks/anonymize')
def preview_anonymize():
    b = request.get_json(silent=True) or {}
    raw = str(b.get('text') or b.get('content') or '')
    cleaned, redactions, count = anonymize_text(raw)
    return jsonify({
        'original_length': len(raw),
        'anonymized_text': cleaned,
        'content': cleaned,
        'redactions': redactions,
        'redactionCount': count,
    })


@app.post('/api/v1/feedbacks')
def add_feedback():
    if not mutation_allowed():
        return bad('Cần mã quản trị để thay đổi dữ liệu', 403)
    b = request.get_json(silent=True) or {}
    text = (b.get('text') or b.get('content') or '').strip()
    if len(text.split()) < 3 or len(text) > MAX_LEN:
        return bad('Ý kiến cần từ 3 từ và không quá %d ký tự' % MAX_LEN)

    auto_anonymize = bool(b.get('anonymize', False))
    redactions = []
    if auto_anonymize:
        text, redactions, _ = anonymize_text(text)
    elif check_sensitive(text):
        return bad('Không lưu dữ liệu có số điện thoại, email hoặc chuỗi số dài. Hãy ẩn danh ý kiến hoặc bật tự động ẩn danh.')

    duplicate_id = database.find_by_text(text)
    if duplicate_id:
        return bad('Ý kiến này đã tồn tại trong kho (' + duplicate_id + ')', 409)

    manual_topic = b.get('topic')
    manual_sentiment = b.get('sentiment')
    sentiment, topic = classify_one(text, schema='base44')
    if manual_topic in ALL_TOPICS:
        topic = manual_topic
    if manual_sentiment in SENTS:
        sentiment = manual_sentiment

    new_id = (b.get('feedback_id') or b.get('id') or ('FB-' + uuid.uuid4().hex[:8].upper())).strip()
    if database.get_feedback(new_id):
        return bad('Mã phản hồi đã tồn tại (' + new_id + ')', 409)

    source = (b.get('source') or 'open_comment').strip()
    if source not in SOURCES and source != 'user':
        source = 'other'
    row = {
        'id': new_id,
        'text': text,
        'topic': topic,
        'sentiment': sentiment,
        'source': source,
        'course_id': (b.get('course_id') or '').strip(),
        'course_name': (b.get('course_name') or '').strip(),
        'semester': (b.get('semester') or '').strip(),
        'aspect': (b.get('aspect') or '').strip(),
        'anonymized': 'yes',
        'verification_status': (b.get('verification_status') if b.get('verification_status') in VERIFICATION_STATUSES else 'unverified'),
        'data_origin': (b.get('data_origin') if b.get('data_origin') in DATA_ORIGINS else 'real'),
    }
    store.add_many([row], actor='user')
    resp = _public_feedback(row)
    resp.update({
        'status': 'indexed',
        'redactions': redactions,
        'redactionCount': sum(r['count'] for r in redactions),
        'analysis': 'Tự động phân tích; có thể chỉnh sửa thủ công.',
    })
    return jsonify(resp), 201


@app.post('/api/v1/feedbacks/import')
def import_feedbacks():
    """Nhập CSV theo đúng lược đồ EduThinks (feedback_id,content,course_id,...) hoặc định dạng cũ (id,text,...)."""
    if not mutation_allowed():
        return bad('Cần mã quản trị để nhập dữ liệu', 403)
    csv_text = ''
    if request.files.get('file'):
        csv_text = request.files['file'].read().decode('utf-8-sig', errors='replace')
    else:
        b = request.get_json(silent=True) or {}
        csv_text = str(b.get('csv') or '')
    if not csv_text.strip():
        return bad('Thiếu dữ liệu CSV để nhập')

    reader = csv.DictReader(io.StringIO(csv_text.lstrip('\ufeff')))
    rows_to_add = []
    skipped = []
    redacted_total = 0
    overwrite = request.args.get('overwrite') == '1'
    seen_ids, seen_texts = set(), set()
    existing = database.all_feedbacks()   # đọc kho một lần
    existing_ids = {r['id'] for r in existing}
    existing_texts = {' '.join(r['text'].lower().split()): r['id'] for r in existing}
    
    for idx, raw in enumerate(reader, start=2):
        text = (raw.get('content') or raw.get('text') or '').strip()
        if len(text.split()) < 3:
            skipped.append({'row': idx, 'reason': 'Nội dung trống hoặc dưới 3 từ'})
            continue
        cleaned, _, red_count = anonymize_text(text)
        redacted_total += red_count
        normalized = ' '.join(cleaned.lower().split())
        if len(cleaned) > MAX_LEN:
            skipped.append({'row': idx, 'reason': 'Nội dung quá %d ký tự' % MAX_LEN})
            continue
        duplicate = existing_texts.get(normalized)
        if normalized in seen_texts or (duplicate and not (overwrite and duplicate == (raw.get('feedback_id') or raw.get('id') or '').strip())):
            skipped.append({'row': idx, 'reason': 'Trùng nội dung trong kho'})
            continue

        item_id = (raw.get('feedback_id') or raw.get('id') or ('IMP-' + uuid.uuid4().hex[:8].upper())).strip()
        if item_id in seen_ids:
            skipped.append({'row': idx, 'reason': 'Trùng mã trong tệp (' + item_id + ')'})
            continue
        if not overwrite and item_id in existing_ids:
            skipped.append({'row': idx, 'reason': 'Mã đã có trong kho (' + item_id + ')'})
            continue
        seen_ids.add(item_id)
        seen_texts.add(normalized)
        raw_topic = (raw.get('topic') or '').strip()
        raw_sent = (raw.get('sentiment') or '').strip()
        if raw_topic in ALL_TOPICS and raw_sent in SENTS:
            sent, topic = raw_sent, raw_topic
        else:
            auto_sent, auto_topic = classify_local_base44(cleaned)
            sent = raw_sent if raw_sent in SENTS else auto_sent
            topic = raw_topic if raw_topic in ALL_TOPICS else auto_topic

        source = (raw.get('source') or 'imported_file').strip()
        rows_to_add.append({
            'id': item_id,
            'text': cleaned,
            'topic': topic,
            'sentiment': sent,
            'source': source,
            'course_id': (raw.get('course_id') or '').strip(),
            'course_name': (raw.get('course_name') or '').strip(),
            'semester': (raw.get('semester') or '').strip(),
            'aspect': (raw.get('aspect') or '').strip(),
            'anonymized': 'yes',
            'verification_status': 'unverified',
            'data_origin': 'imported',
            'created_at': (raw.get('created_at') or '').strip() or None,
        })

    if rows_to_add:
        store.upsert_many(rows_to_add, actor='import')
    return jsonify({
        'status': 'imported',
        'imported_count': len(rows_to_add),
        'skipped_count': len(skipped),
        'redactionCount': redacted_total,
        'skipped': skipped[:50],
    })


@app.get('/api/v1/feedbacks/export')
def export_feedbacks():
    """Xuất CSV theo lược đồ chuẩn EduThinks (?template=1 để tải mẫu)."""
    if not request.args.get('template') and not mutation_allowed():
        return bad('Cần mã quản trị để xuất dữ liệu', 403)
    output = io.StringIO()
    if request.args.get('template'):
        writer = csv.writer(output)
        writer.writerow(BASE44_CSV_COLUMNS)
        writer.writerows(_BASE44_TEMPLATE_ROWS)
        return Response(
            '\ufeff' + output.getvalue(),
            mimetype='text/csv; charset=utf-8',
            headers={'Content-Disposition': 'attachment; filename=eduthinks-feedback-template.csv'},
        )

    rows = _merged_feedbacks()
    if request.args.get('format') == 'legacy':
        writer = csv.DictWriter(output, fieldnames=['id', 'text', 'sentiment', 'topic', 'source'])
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r[k] for k in ('id', 'text', 'sentiment', 'topic', 'source')})
        filename = 'feedback-legacy.csv'
    else:
        writer = csv.DictWriter(output, fieldnames=BASE44_CSV_COLUMNS)
        writer.writeheader()
        for r in rows:
            writer.writerow({
                'feedback_id': r['id'],
                'content': r['text'],
                'course_id': r['course_id'],
                'course_name': r['course_name'],
                'semester': r['semester'],
                'created_at': (r['created_at'] or '')[:10],
                'source': r['source'] if r['source'] in SOURCES else 'imported_file',
                'sentiment': r['sentiment'],
                'topic': to_base44_topic(r['topic']),
                'aspect': r['aspect'],
                'anonymized': r['anonymized'] or 'yes',
            })
        filename = 'eduthinks-feedback.csv'
    return Response(
        '\ufeff' + output.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename={filename}'},
    )


@app.get('/api/v1/feedbacks/<item_id>')
@admin_only
def get_one_feedback(item_id):
    row = database.get_feedback(item_id)
    if not row:
        return bad('Không tìm thấy ý kiến này', 404)
    return jsonify(_public_feedback(row))


@app.put('/api/v1/feedbacks/<item_id>')
def update_feedback(item_id):
    if not mutation_allowed():
        return bad('Cần mã quản trị để thay đổi dữ liệu', 403)
    row = database.get_feedback(item_id)
    if not row:
        return bad('Không tìm thấy ý kiến này', 404)
    b = request.get_json(silent=True) or {}
    text = (b.get('text') or b.get('content') or row['text']).strip()
    topic = b.get('topic') or row['topic']
    sentiment = b.get('sentiment') or row['sentiment']
    if len(text.split()) < 3 or len(text) > MAX_LEN:
        return bad('Ý kiến cần từ 3 từ và không quá %d ký tự' % MAX_LEN)
    if topic not in ALL_TOPICS or sentiment not in SENTS:
        return bad('Chủ đề hoặc cảm xúc không hợp lệ')
    if b.get('anonymize'):
        text, _, _ = anonymize_text(text)
    elif check_sensitive(text):
        return bad('Không lưu dữ liệu có số điện thoại, email hoặc chuỗi số dài.')

    v_status = b.get('verification_status')
    if v_status not in VERIFICATION_STATUSES:
        v_status = 'corrected' if (topic != row['topic'] or sentiment != row['sentiment']) else row.get('verification_status', 'unverified')

    updated = {
        'id': item_id,
        'text': text,
        'topic': topic,
        'sentiment': sentiment,
        'source': b.get('source') or row['source'],
        'course_id': b.get('course_id') if b.get('course_id') is not None else row.get('course_id', ''),
        'course_name': b.get('course_name') if b.get('course_name') is not None else row.get('course_name', ''),
        'semester': b.get('semester') if b.get('semester') is not None else row.get('semester', ''),
        'aspect': b.get('aspect') if b.get('aspect') is not None else row.get('aspect', ''),
        'anonymized': row.get('anonymized', 'yes'),
        'verification_status': v_status,
        'data_origin': b.get('data_origin') if b.get('data_origin') in DATA_ORIGINS else row.get('data_origin', 'real'),
        'created_at': row.get('created_at'),
    }
    store.upsert_many([updated], actor='admin')
    return jsonify(_public_feedback(updated))


@app.get('/api/v1/feedbacks')
@admin_only
def list_feedbacks():
    rows = _merged_feedbacks()
    topic = request.args.get('topic') or None
    sentiment = request.args.get('sentiment') or None
    course_id = request.args.get('course_id') or None
    semester = request.args.get('semester') or None
    source = request.args.get('source') or None
    v_status = request.args.get('verification_status') or None
    q = (request.args.get('q') or '').strip().lower()

    if topic:
        equiv = set(topic_equivalents(topic))
        rows = [r for r in rows if r['topic'] in equiv or r['topic_base44'] == topic]
    if sentiment:
        rows = [r for r in rows if r['sentiment'] == sentiment]
    if course_id:
        rows = [r for r in rows if r['course_id'] == course_id]
    if semester:
        rows = [r for r in rows if r['semester'] == semester]
    if source:
        rows = [r for r in rows if r['source'] == source]
    if v_status:
        rows = [r for r in rows if r['verification_status'] == v_status]
    if q:
        rows = [r for r in rows if q in r['text'].lower() or q in r['id'].lower() or q in r['course_id'].lower()]

    sort_key = request.args.get('sort') or ''
    if sort_key == '-created_at':
        rows.sort(key=lambda r: r['created_at'], reverse=True)
    elif sort_key == 'created_at':
        rows.sort(key=lambda r: r['created_at'])
    elif sort_key == '-feedback_id':
        rows.sort(key=lambda r: r['id'], reverse=True)
    elif sort_key == 'feedback_id':
        rows.sort(key=lambda r: r['id'])

    total = len(rows)
    try:
        offset = max(int(request.args.get('offset', 0)), 0)
        limit = int(request.args.get('limit', 0))
    except ValueError:
        return bad('offset/limit phải là số')
    if limit > 0:
        rows = rows[offset:offset + limit]
    return jsonify({'feedbacks': rows, 'total': total})


@app.post('/api/v1/feedbacks/batch-delete')
def batch_delete_feedbacks():
    if not mutation_allowed():
        return bad('Cần mã quản trị để thay đổi dữ liệu', 403)
    b = request.get_json(silent=True) or {}
    ids = b.get('ids')
    if not isinstance(ids, list) or not ids:
        return bad('Cần danh sách ids không rỗng')
    deleted = [item_id for item_id in ids if store.delete(str(item_id))]
    return jsonify({'deleted': deleted, 'deleted_count': len(deleted)})


@app.delete('/api/v1/feedbacks/<item_id>')
def delete_feedback(item_id):
    if not mutation_allowed():
        return bad('Cần mã quản trị để thay đổi dữ liệu', 403)
    if not store.delete(item_id):
        return bad('Không tìm thấy ý kiến này', 404)
    return jsonify({'id': item_id, 'status': 'deleted'})


# === Courses ===

@app.get('/api/v1/courses')
def list_courses():
    return jsonify({'courses': database.list_courses()})


@app.post('/api/v1/courses')
def create_course():
    if not mutation_allowed():
        return bad('Cần mã quản trị để quản lý học phần', 403)
    b = request.get_json(silent=True) or {}
    course_id = (b.get('course_id') or '').strip()
    course_name = (b.get('course_name') or '').strip()
    if not course_id or not course_name:
        return bad('Cần course_id và course_name')
    course = database.upsert_course(
        course_id=course_id,
        course_name=course_name,
        department=b.get('department') or '',
        semester=b.get('semester') or '',
        description=b.get('description') or '',
        status=b.get('status') or 'active',
    )
    return jsonify(course), 201


@app.put('/api/v1/courses/<course_id>')
def update_course(course_id):
    if not mutation_allowed():
        return bad('Cần mã quản trị để quản lý học phần', 403)
    existing = database.get_course(course_id)
    if not existing:
        return bad('Không tìm thấy học phần', 404)
    b = request.get_json(silent=True) or {}
    course = database.upsert_course(
        course_id=course_id,
        course_name=(b.get('course_name') or existing['course_name']).strip(),
        department=b.get('department') if b.get('department') is not None else existing['department'],
        semester=b.get('semester') if b.get('semester') is not None else existing['semester'],
        description=b.get('description') if b.get('description') is not None else existing['description'],
        status=b.get('status') if b.get('status') is not None else existing['status'],
    )
    return jsonify(course)


@app.delete('/api/v1/courses/<course_id>')
def delete_course(course_id):
    if not mutation_allowed():
        return bad('Cần mã quản trị để quản lý học phần', 403)
    if not database.delete_course(course_id):
        return bad('Không tìm thấy học phần', 404)
    return jsonify({'course_id': course_id, 'status': 'deleted'})


@app.get('/api/v1/admin/history')
def feedback_history():
    if not mutation_allowed():
        return bad('Cần mã quản trị để xem nhật ký', 403)
    return jsonify({'history': database.history()})


@app.get('/api/v1/admin/token/validate')
def validate_admin_token():
    if not os.getenv('ADMIN_TOKEN', '').strip():
        return bad('Máy chủ chưa cấu hình ADMIN_TOKEN nên không thể xác thực mã quản trị', 409)
    if not mutation_allowed():
        return bad('Mã quản trị không đúng', 403)
    return jsonify({'valid': True})


if __name__ == '__main__':
    if HOST not in ('127.0.0.1', 'localhost') and not os.getenv('ADMIN_TOKEN', '').strip():
        logging.warning('Đang mở ra ngoài máy mà chưa đặt ADMIN_TOKEN: ai cũng sửa và xóa được dữ liệu.')
    app.run(host=HOST, port=PORT)
