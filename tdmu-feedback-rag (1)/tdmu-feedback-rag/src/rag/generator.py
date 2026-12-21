from src.config import (
    API_KEY, LLM_MODEL, MIN_SCORE, TOP_K,
    GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL,
    OLLAMA_URL, OLLAMA_MODEL,
)
from src.rag import store
import logging

REFUSE = 'Không đủ thông tin trong dữ liệu để trả lời.'
AI_OFF = 'Chưa cấu hình provider AI, nên bên dưới chỉ là các ý kiến gần nhất với câu hỏi.'
SYSTEM = ('Bạn là trợ lý phân tích ý kiến phản hồi của sinh viên.\n'
          'Quy tắc bắt buộc:\n'
          '1. CHỈ dùng thông tin trong phần NGỮ CẢNH, không dùng kiến thức bên ngoài.\n'
          '2. Mỗi nhận định hoặc gợi ý phải kèm nguồn dạng [id], ví dụ [vsfc_00012].\n'
          '3. Nếu NGỮ CẢNH không đủ để trả lời, chỉ trả lời đúng một câu: ' + REFUSE + '\n'
          '4. Trả lời tiếng Việt, ngắn gọn, theo mẫu:\nTóm tắt: ...\nGợi ý: 2-3 gợi ý hành động.')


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
                model=LLM_MODEL, max_tokens=max_tokens,
                system=system, messages=[{'role': 'user', 'content': user}],
            )
            return r.content[0].text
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
                'generationConfig': {'maxOutputTokens': max_tokens},
            }).encode('utf-8')
            req = urllib.request.Request(url, data=payload,
                                         headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode('utf-8'))
            return result['candidates'][0]['content']['parts'][0]['text']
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
                'max_tokens': max_tokens,
            }).encode('utf-8')
            req = urllib.request.Request(
                url, data=payload,
                headers={'Authorization': 'Bearer ' + GROQ_API_KEY,
                         'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode('utf-8'))
            return result['choices'][0]['message']['content']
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
        with urllib.request.urlopen(req, timeout=3) as response:
            result = json.loads(response.read().decode('utf-8'))
        return result['message']['content']
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, json.JSONDecodeError):
        if configured_failures:
            raise RuntimeError('Các provider AI đã cấu hình đều không trả lời được: ' +
                               ', '.join(configured_failures))
        return None


def answer(question, topic=None, sentiment=None, top_k=None, overview=False, history=None):
    if overview:                                   # nút "Điểm yếu chính"...: lấy mẫu theo bộ lọc
        hits = store.sample(topic, sentiment, 20)
        if not hits:
            return {'answer': REFUSE, 'refused': True, 'citations': []}
    else:                                          # câu hỏi tự do: tìm ý kiến giống câu hỏi nhất
        hits = store.search(question, top_k or TOP_K, topic, sentiment)
        if not hits or hits[0]['score'] < MIN_SCORE:
            return {'answer': REFUSE, 'refused': True, 'citations': []}
    context = '\n'.join('[' + h['id'] + '] (' + h['topic'] + ', ' + h['sentiment'] + ') ' + h['text'] for h in hits)
    history_text = ''
    if history:
        recent = history[-8:]
        history_text = '\n\nLỊCH SỬ HỘI THOẠI GẦN NHẤT:\n' + '\n'.join(
            ('Người dùng: ' if item.get('role') == 'user' else 'Trợ lý: ') + str(item.get('text', '')).strip()
            for item in recent
            if isinstance(item, dict) and str(item.get('text', '')).strip()
        )
    text = llm(SYSTEM, 'NGỮ CẢNH:\n' + context + history_text + '\n\nCÂU HỎI HIỆN TẠI: ' + question)
    if text is None:
        return {'answer': AI_OFF, 'refused': False, 'citations': hits}
    return {'answer': text, 'refused': REFUSE in text, 'citations': hits}


def insights(topic=None):
    """Điểm mạnh và điểm yếu nổi bật. Trả về None nếu AI đang tắt."""
    parts = []
    for s, name in [('negative', 'Ý kiến tiêu cực'), ('positive', 'Ý kiến tích cực')]:
        rows = store.sample(topic, s, 25)
        parts.append(name + ':\n' + '\n'.join('- ' + r['text'] for r in rows))
    return llm('Bạn tóm tắt ý kiến sinh viên, chỉ dựa vào dữ liệu được đưa, không bịa. '
               'Nêu 3 điểm yếu rồi 3 điểm mạnh chính, mỗi điểm một dòng.', '\n\n'.join(parts))


def recommendation(topic=None):
    """Tạo lưu ý học tập và gợi ý chuẩn bị chỉ dựa trên ý kiến truy hồi."""
    hits = store.search(
        'Kinh nghiệm học tập, khó khăn, cách chuẩn bị và lưu ý trước khi học',
        TOP_K, topic, None,
    )
    if not hits:
        return {'answer': REFUSE, 'refused': True, 'citations': []}
    context = '\n'.join(
        '[' + h['id'] + '] (' + h['topic'] + ', ' + h['sentiment'] + ') ' + h['text']
        for h in hits
    )
    system = (
        'Bạn tư vấn học tập cho sinh viên chỉ dựa trên ý kiến được truy hồi.\n'
        'KHÔNG khẳng định thông tin ngoài ngữ cảnh.\n'
        'Trình bày:\nTóm tắt: ...\nLưu ý trước khi học: 2-3 gợi ý.\n'
        'Cách chuẩn bị: 2-3 gợi ý.\nMỗi nhận định phải kèm mã nguồn [id].'
    )
    text = llm(system, 'NGỮ CẢNH:\n' + context)
    if text is None:
        return {
            'answer': ('Chưa cấu hình provider AI nên hệ thống chưa thể sinh khuyến nghị. '
                       'Các ý kiến dưới đây chỉ là nguồn tham khảo, không phải lời khuyên được tạo tự động.'),
            'refused': True,
            'citations': hits,
        }
    return {'answer': text, 'refused': REFUSE in text, 'citations': hits}
