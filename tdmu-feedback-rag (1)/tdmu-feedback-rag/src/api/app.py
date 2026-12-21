import uuid
from collections import Counter
from flask import Flask, jsonify, request
from src.config import ROOT, TOPICS, SENTS, EMBEDDER, API_KEY, TOP_K, ollama_available
from src.rag import store, generator
from src import database
from src.sentiment.classify import classify_one, check_sensitive
import os
import logging
from flask import Response
from src.config import GEMINI_API_KEY, GROQ_API_KEY

app = Flask(__name__, static_folder=str(ROOT / 'web'), static_url_path='')
MAX_LEN = 500          # số ký tự tối đa của một câu hỏi hoặc một ý kiến
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
database.init_db()
store.sync_database()
if store.count():      # chạy thử một truy vấn lúc khởi động để câu hỏi đầu tiên không bị chậm
    store.search('khởi động', 1)


@app.after_request
def secure(resp):
    """Chỉ cho tải script/style cùng nguồn; chặn đoán kiểu file và lộ referrer."""
    resp.headers['Content-Security-Policy'] = ("default-src 'self'; base-uri 'none'; "
                                               "form-action 'self'; frame-ancestors 'none'")
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Referrer-Policy'] = 'no-referrer'
    return resp


def bad(msg, code=400):
    return jsonify({'error': msg}), code


def mutation_allowed():
    token = os.getenv('ADMIN_TOKEN', '').strip()
    if not token:
        return True
    return request.headers.get('X-Admin-Token') == token


@app.get('/')
def home():
    return app.send_static_file('index.html')


@app.get('/api/v1/health')
def health():
    ai_enabled = bool(API_KEY or GEMINI_API_KEY or GROQ_API_KEY)
    ai_enabled = ai_enabled or ollama_available()
    return jsonify({'status': 'ok', 'docs_count': store.count(), 'embedder': EMBEDDER, 'ai': ai_enabled})


@app.get('/api/v1/analytics/summary')
def summary():
    topic = request.args.get('topic') or None
    if topic and topic not in TOPICS:
        return bad('Chủ đề không hợp lệ')
    pairs = Counter((m['topic'], m['sentiment']) for m in store.all_metadata())
    by_topic = [{'topic': t, **{s: pairs[(t, s)] for s in SENTS}} for t in TOPICS if not topic or t == topic]
    out = {'total': sum(sum(r[s] for s in SENTS) for r in by_topic),
           'sentiment': {s: sum(r[s] for r in by_topic) for s in SENTS},
           'by_topic': by_topic}
    if request.args.get('insights'):
        try:
            out['insights'] = generator.insights(topic)
        except Exception:
            return bad('AI chưa trả lời được lúc này, bạn thử lại sau nhé.', 502)
    return jsonify(out)


@app.post('/api/v1/rag/query')
def rag_query():
    b = request.get_json(silent=True) or {}
    question = (b.get('question') or '').strip()
    topic, sentiment = b.get('topic') or None, b.get('sentiment') or None
    if not question or len(question) > MAX_LEN:
        return bad('Câu hỏi cần có nội dung và không quá %d ký tự' % MAX_LEN)
    if (topic and topic not in TOPICS) or (sentiment and sentiment not in SENTS):
        return bad('Chủ đề hoặc cảm xúc không hợp lệ')
    try:
        top_k = min(max(int(b.get('top_k') or TOP_K), 1), 20)
    except (TypeError, ValueError):
        return bad('top_k phải là số')
    try:
        return jsonify(generator.answer(question, topic, sentiment, top_k, bool(b.get('overview'))))
    except Exception:
        return bad('AI chưa trả lời được lúc này, bạn thử lại sau nhé.', 502)


@app.post('/api/v1/recommendations')
def recommendations():
    b = request.get_json(silent=True) or {}
    topic = b.get('topic') or None
    if topic and topic not in TOPICS:
        return bad('Chủ đề không hợp lệ')
    try:
        return jsonify(generator.recommendation(topic))
    except Exception:
        return bad('Không thể tạo khuyến nghị lúc này, vui lòng thử lại.', 502)


@app.post('/api/v1/survey')
def submit_survey():
    b = request.get_json(silent=True) or {}
    values = []
    for key in ('usefulness', 'ease_of_use', 'trust'):
        try:
            value = int(b.get(key))
        except (TypeError, ValueError):
            return bad('Các mức đánh giá phải là số từ 1 đến 5')
        if value not in range(1, 6):
            return bad('Các mức đánh giá phải nằm trong thang 1 đến 5')
        values.append(value)
    comment = str(b.get('comment') or '').strip()
    if len(comment) > 1000:
        return bad('Nhận xét không quá 1000 ký tự')
    survey_id = database.add_survey(*values, comment)
    return jsonify({'id': survey_id, 'status': 'saved'}), 201


@app.get('/api/v1/survey/export')
def export_survey():
    if not mutation_allowed():
        return bad('Cần mã quản trị để xuất dữ liệu khảo sát', 403)
    import csv
    import io
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=['id', 'usefulness', 'ease_of_use', 'trust', 'comment', 'created_at'])
    writer.writeheader()
    writer.writerows(database.survey_rows())
    return Response(output.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=eduthinks-survey.csv'})


@app.post('/api/v1/feedbacks')
def add_feedback():
    if not mutation_allowed():
        return bad('Cần mã quản trị để thay đổi dữ liệu', 403)
    b = request.get_json(silent=True) or {}
    text = (b.get('text') or '').strip()
    if len(text.split()) < 3 or len(text) > MAX_LEN:
        return bad('Ý kiến cần từ 3 từ và không quá %d ký tự' % MAX_LEN)
    if check_sensitive(text):
        return bad('Không lưu dữ liệu có số điện thoại, email hoặc chuỗi số dài. Hãy ẩn danh ý kiến.')
    duplicate_id = database.find_by_text(text)
    if duplicate_id:
        return bad('Ý kiến này đã tồn tại trong kho (' + duplicate_id + ')', 409)
    manual_topic = b.get('topic')
    manual_sentiment = b.get('sentiment')
    sentiment, topic = classify_one(text)
    if manual_topic in TOPICS:
        topic = manual_topic
    if manual_sentiment in SENTS:
        sentiment = manual_sentiment
    new_id = 'user_' + uuid.uuid4().hex[:8]
    row = {'id': new_id, 'text': text, 'topic': topic, 'sentiment': sentiment, 'source': 'user'}
    store.add_many([row], actor='user')
    return jsonify({'id': new_id, 'status': 'indexed', 'topic': topic, 'sentiment': sentiment,
                    'analysis': 'Tự động phân tích; có thể chỉnh sửa thủ công.'}), 201


@app.put('/api/v1/feedbacks/<item_id>')
def update_feedback(item_id):
    if not mutation_allowed():
        return bad('Cần mã quản trị để thay đổi dữ liệu', 403)
    row = database.get_feedback(item_id)
    if not row:
        return bad('Không tìm thấy ý kiến này', 404)
    b = request.get_json(silent=True) or {}
    text = (b.get('text') or row['text']).strip()
    topic = b.get('topic') or row['topic']
    sentiment = b.get('sentiment') or row['sentiment']
    if len(text.split()) < 3 or len(text) > MAX_LEN:
        return bad('Ý kiến cần từ 3 từ và không quá %d ký tự' % MAX_LEN)
    if topic not in TOPICS or sentiment not in SENTS:
        return bad('Chủ đề hoặc cảm xúc không hợp lệ')
    if check_sensitive(text):
        return bad('Không lưu dữ liệu có số điện thoại, email hoặc chuỗi số dài.')
    updated = {'id': item_id, 'text': text, 'topic': topic,
               'sentiment': sentiment, 'source': row['source']}
    store.upsert_many([updated], actor='admin')
    return jsonify(updated)


@app.get('/api/v1/feedbacks')
def list_feedbacks():
    r = store._coll().get(include=['documents', 'metadatas'])
    rows = [{'id': i, 'text': d, 'topic': m['topic'], 'sentiment': m['sentiment'],
             'source': m.get('source', 'unknown')}
            for i, d, m in zip(r['ids'], r['documents'], r['metadatas'])]
    return jsonify({'feedbacks': rows})


@app.get('/api/v1/admin/history')
def feedback_history():
    if not mutation_allowed():
        return bad('Cần mã quản trị để xem nhật ký', 403)
    return jsonify({'history': database.history()})


@app.delete('/api/v1/feedbacks/<item_id>')
def delete_feedback(item_id):
    if not mutation_allowed():
        return bad('Cần mã quản trị để thay đổi dữ liệu', 403)
    if not store.delete(item_id):
        return bad('Không tìm thấy ý kiến này', 404)
    return jsonify({'id': item_id, 'status': 'deleted'})


if __name__ == '__main__':
    app.run()          # chỉ lắng nghe 127.0.0.1:5000, không bật debug
