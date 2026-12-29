from src.config import (
    API_KEY, LLM_MODEL, MIN_SCORE, TOP_K, CONTEXT_CHAR_LIMIT,
    GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL,
    OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT,
)
from src.rag import store
import logging

REFUSE = 'Không đủ thông tin trong dữ liệu để trả lời.'
AI_OFF = 'Chưa cấu hình provider AI, nên bên dưới chỉ là các ý kiến gần nhất với câu hỏi.'
SYSTEM = ('Bạn là trợ lý phân tích ý kiến phản hồi của sinh viên (EduThinks).\n'
          'Quy tắc bắt buộc:\n'
          '1. CHỈ dùng thông tin trong phần NGỮ CẢNH, không dùng kiến thức bên ngoài.\n'
          '2. Mỗi nhận định hoặc gợi ý phải kèm nguồn dạng [id], ví dụ [vsfc_00012] hoặc [FB-9001].\n'
          '3. Nếu NGỮ CẢNH không đủ để trả lời, chỉ trả lời đúng một câu: ' + REFUSE + '\n'
          '4. Trả lời tiếng Việt, ngắn gọn, theo mẫu:\nTóm tắt: ...\nGợi ý: 2-3 gợi ý hành động.')


# Model đời mới dùng một phần token để suy luận trước khi viết, nên cần hạn mức rộng hơn độ dài câu trả lời.
REASONING_BUDGET = 4000


def _non_empty(text):
    if not (text or '').strip():
        raise ValueError('LLM trả về nội dung rỗng')
    return text


def llm(system, user, max_tokens=700):
    """Thử Anthropic, Gemini, Groq, rồi Ollama miễn phí/local; trả về None khi chưa có provider."""
    import json
    import urllib.request
    import urllib.error
    configured_failures = []

    if API_KEY:
        try:
            from anthropic import Anthropic
            r = Anthropic(api_key=API_KEY).messages.create(
                model=LLM_MODEL, max_tokens=max(max_tokens, REASONING_BUDGET),
                system=system, messages=[{'role': 'user', 'content': user}],
            )
            return _non_empty(''.join(b.text for b in r.content if b.type == 'text'))
        except Exception as exc:
            logging.warning('Anthropic request failed: %s', type(exc).__name__)
            configured_failures.append('Anthropic')

    if GEMINI_API_KEY:
        try:
            url = ('https://generativelanguage.googleapis.com/v1beta/models/' +
                   GEMINI_MODEL + ':generateContent?key=' + GEMINI_API_KEY)
            payload = json.dumps({
                'system_instruction': {'parts': [{'text': system}]},
                'contents': [{'parts': [{'text': user}]}],
                'generationConfig': {'maxOutputTokens': max(max_tokens, REASONING_BUDGET)},
            }).encode('utf-8')
            req = urllib.request.Request(url, data=payload,
                                         headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode('utf-8'))
            parts = result['candidates'][0]['content']['parts']
            return _non_empty(''.join(p.get('text', '') for p in parts if not p.get('thought')))
        except Exception as exc:
            logging.warning('Gemini request failed: %s', type(exc).__name__)
            configured_failures.append('Gemini')

    if GROQ_API_KEY:
        try:
            url = 'https://api.groq.com/openai/v1/chat/completions'
            payload = json.dumps({
                'model': GROQ_MODEL,
                'messages': [
                    {'role': 'system', 'content': system},
                    {'role': 'user', 'content': user},
                ],
                'max_completion_tokens': max(max_tokens, REASONING_BUDGET),
            }).encode('utf-8')
            req = urllib.request.Request(
                url, data=payload,
                headers={'Authorization': 'Bearer ' + GROQ_API_KEY,
                         'Content-Type': 'application/json',
                         'User-Agent': 'eduthinks/1.0'},
            )
            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode('utf-8'))
            return _non_empty(result['choices'][0]['message']['content'])
        except Exception as exc:
            logging.warning('Groq request failed: %s', type(exc).__name__)
            configured_failures.append('Groq')

    try:
        payload = json.dumps({
            'model': OLLAMA_MODEL,
            'messages': [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': user},
            ],
            'stream': False,
        }).encode('utf-8')
        req = urllib.request.Request(
            OLLAMA_URL.rstrip('/') + '/api/chat',
            data=payload,
            headers={'Content-Type': 'application/json'},
        )
        with urllib.request.urlopen(req, timeout=OLLAMA_TIMEOUT) as response:
            result = json.loads(response.read().decode('utf-8'))
        return result['message']['content']
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, json.JSONDecodeError):
        if configured_failures:
            raise RuntimeError('Các provider AI đã cấu hình đều không trả lời được: ' +
                               ', '.join(configured_failures))
        return None


def _format_context(hits):
    lines, total = [], 0
    for h in hits:
        meta = [h['topic'], h['sentiment']]
        if h.get('course_id'):
            meta.append(h['course_id'])
        if h.get('semester'):
            meta.append(h['semester'])
        line = '[' + h['id'] + '] (' + ', '.join(meta) + ') ' + h['text']
        if total + len(line) > CONTEXT_CHAR_LIMIT and lines:
            break
        lines.append(line)
        total += len(line) + 1
    return '\n'.join(lines)


def _redact_query(text):
    from src.sentiment.classify import anonymize_text
    cleaned, _, _ = anonymize_text(text)
    return cleaned


def answer(question, topic=None, sentiment=None, top_k=None, overview=False,
           history=None, course_id=None, semester=None, mode='rag'):
    safe_question = _redact_query(question)

    if mode in ('baseline', 'direct'):
        text = llm(
            'Bạn là trợ lý tư vấn học tập (chế độ đối chứng không dùng RAG). Trả lời ngắn gọn bằng tiếng Việt.',
            safe_question,
        )
        if text is None:
            return {'answer': AI_OFF, 'refused': False, 'citations': [], 'mode': mode}
        return {'answer': text, 'refused': False, 'citations': [], 'mode': mode}

    if overview:                                   # nút "Điểm yếu chính"...: lấy mẫu theo bộ lọc
        hits = store.sample(topic, sentiment, 20, course_id=course_id, semester=semester)
        if not hits:
            return {'answer': REFUSE, 'refused': True, 'citations': [], 'mode': 'rag'}
    else:                                          # câu hỏi tự do: tìm ý kiến giống câu hỏi nhất
        hits = store.search(safe_question, top_k or TOP_K, topic, sentiment,
                            course_id=course_id, semester=semester)
        if not hits or max(h.get('similarity', h['score']) for h in hits) < MIN_SCORE:
            return {'answer': REFUSE, 'refused': True, 'citations': [], 'mode': 'rag'}

    context = _format_context(hits)
    history_text = ''
    if history:
        recent = history[-8:]
        history_text = '\n\nLỊCH SỬ HỘI THOẠI GẦN NHẤT:\n' + '\n'.join(
            ('Người dùng: ' if item.get('role') == 'user' else 'Trợ lý: ') +
            _redact_query(str(item.get('text') or item.get('content') or '').strip())
            for item in recent
            if isinstance(item, dict) and str(item.get('text') or item.get('content') or '').strip()
        )
    text = llm(SYSTEM, 'NGỮ CẢNH:\n' + context + history_text + '\n\nCÂU HỎI HIỆN TẠI: ' + safe_question)
    if text is None:
        return {'answer': AI_OFF, 'refused': False, 'citations': hits, 'mode': 'rag'}
    return {'answer': text, 'refused': REFUSE in text, 'citations': hits, 'mode': 'rag'}


def insights(topic=None, course_id=None, semester=None):
    """Điểm mạnh và điểm yếu nổi bật. Trả về None nếu AI đang tắt."""
    parts = []
    for s, name in [('negative', 'Ý kiến tiêu cực'), ('positive', 'Ý kiến tích cực')]:
        rows = store.sample(topic, s, 25, course_id=course_id, semester=semester)
        parts.append(name + ':\n' + '\n'.join('- ' + r['text'] for r in rows))
    return llm('Bạn tóm tắt ý kiến sinh viên, chỉ dựa vào dữ liệu được đưa, không bịa. '
               'Nêu 3 điểm yếu rồi 3 điểm mạnh chính, mỗi điểm một dòng.', '\n\n'.join(parts))


def recommendation(topic=None, course_id=None, course_name=None, study_style=None):
    """Tạo lưu ý học tập và gợi ý chuẩn bị chỉ dựa trên ý kiến truy hồi."""
    hits = store.search(
        'Kinh nghiệm học tập, khó khăn, cách chuẩn bị và lưu ý trước khi học ' + (course_name or ''),
        TOP_K, topic, None, course_id=course_id,
    )
    if not hits and course_id:
        hits = store.search(
            'Kinh nghiệm học tập, khó khăn, cách chuẩn bị và lưu ý trước khi học',
            TOP_K, topic, None,
        )
    if not hits:
        return {'answer': REFUSE, 'refused': True, 'citations': []}
    context = _format_context(hits)
    system = (
        'Bạn tư vấn học tập cho sinh viên chỉ dựa trên ý kiến được truy hồi.\n'
        'KHÔNG khẳng định thông tin ngoài ngữ cảnh.\n'
        'Trình bày:\nTóm tắt: ...\nLưu ý trước khi học: 2-3 gợi ý.\n'
        'Cách chuẩn bị: 2-3 gợi ý.\nMỗi nhận định phải kèm mã nguồn [id].'
    )
    extras = []
    if course_name or course_id:
        extras.append('Học phần: ' + ' - '.join(x for x in (course_id, course_name) if x))
    if study_style:
        extras.append('Phong cách học ưu tiên: ' + str(study_style))
    user_prompt = 'NGỮ CẢNH:\n' + context + ('\n\n' + '\n'.join(extras) if extras else '')
    text = llm(system, user_prompt)
    if text is None:
        return {
            'answer': ('Chưa cấu hình provider AI nên hệ thống chưa thể sinh khuyến nghị. '
                       'Các ý kiến dưới đây chỉ là nguồn tham khảo, không phải lời khuyên được tạo tự động.'),
            'refused': True,
            'citations': hits,
        }
    return {'answer': text, 'refused': REFUSE in text, 'citations': hits}
