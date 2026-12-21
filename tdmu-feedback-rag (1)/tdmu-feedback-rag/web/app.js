'use strict';

const TOPIC = { lecturer: 'Giảng viên', training_program: 'Chương trình đào tạo', facility: 'Cơ sở vật chất', other: 'Khác' };
const SENT = { positive: 'Tích cực', neutral: 'Trung tính', negative: 'Tiêu cực' };
const SENT_CLASS = { positive: 'pos', neutral: 'neu', negative: 'neg' };
const ROUTES = ['tong-quan', 'hoi-ai', 'khuyen-nghi', 'khao-sat'];
const $ = (selector, root = document) => root.querySelector(selector);
const show = (el, on) => { el.hidden = !on; };

async function api(path, options = {}) {
  const headers = { 'Content-Type': 'application/json' };
  const token = localStorage.getItem('eduthinks.admin_token') || '';
  if (token) headers['X-Admin-Token'] = token;
  const res = await fetch('/api/v1' + path, { ...options, headers: { ...headers, ...(options.headers || {}) } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || 'Có lỗi xảy ra (mã ' + res.status + ')');
  return data;
}

function route() {
  const name = location.hash.replace('#/', '');
  const current = ROUTES.includes(name) ? name : 'tong-quan';
  ROUTES.forEach((r) => show($('#v-' + r), r === current));
  document.querySelectorAll('[data-route]').forEach((a) => {
    if (a.dataset.route === current) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  window.scrollTo(0, 0);
  const heading = $('#h-' + current);
  if (heading) heading.focus({ preventScroll: true });
}

function fillBar(bar, counts) {
  const positive = Number(counts.positive) || 0;
  const neutral = Number(counts.neutral) || 0;
  const negative = Number(counts.negative) || 0;
  const total = positive + neutral + negative || 1;
  bar.querySelector('.pos').style.width = positive * 100 / total + '%';
  bar.querySelector('.neu').style.width = neutral * 100 / total + '%';
  bar.querySelector('.neg').style.width = negative * 100 / total + '%';
  bar.setAttribute('aria-label', 'Tích cực ' + positive + ', trung tính ' + neutral + ', tiêu cực ' + negative);
}

async function loadOverview() {
  show($('#ov-loading'), true);
  ['#ov', '#ov-empty', '#ov-error'].forEach((id) => show($(id), false));
  try {
    const [d, h] = await Promise.all([api('/analytics/summary'), api('/health')]);
    $('#status').textContent = h.docs_count + ' ý kiến · AI ' + (h.ai ? 'đã bật' : 'chưa bật');
    if (d.total === 0) { show($('#ov-empty'), true); return; }
    $('#n-total').textContent = d.total;
    const pct = (k) => Math.round(d.sentiment[k] * 100 / d.total) + '%';
    $('#shares').textContent = pct('positive') + ' tích cực · ' + pct('neutral') + ' trung tính · ' + pct('negative') + ' tiêu cực';
    fillBar($('#bar-all'), d.sentiment);
    const list = $('#topics');
    list.replaceChildren();
    d.by_topic.forEach((t) => {
      const row = $('#t-topic').content.cloneNode(true);
      row.querySelector('.tname').textContent = TOPIC[t.topic];
      row.querySelector('.tnum').textContent = t.positive + t.neutral + t.negative;
      fillBar(row.querySelector('.bar'), t);
      row.querySelector('a').addEventListener('click', () => {
        const radio = $('input[name=topic][value="' + t.topic + '"]');
        if (radio) radio.checked = true;
      });
      list.appendChild(row);
    });
    show($('#note'), d.total < 100);
    $('#note').textContent = 'Dữ liệu chạy thử là bản mẫu. Nạp UIT-VSFC để đánh giá trên dữ liệu thực.';
    show($('#ov'), true);
  } catch (e) {
    $('#ov-error p').textContent = 'Không tải được số liệu: ' + e.message;
    show($('#ov-error'), true);
  } finally {
    show($('#ov-loading'), false);
  }
}
$('#ov-retry').addEventListener('click', loadOverview);

$('#ins-btn').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  if (btn.disabled) return;
  btn.disabled = true;
  $('#ins-out').textContent = 'Đang tổng hợp...';
  try {
    const d = await api('/analytics/summary?insights=1');
    $('#ins-out').textContent = d.insights || 'AI chưa bật. Điền ANTHROPIC_API_KEY vào file .env.';
  } catch (err) {
    $('#ins-out').textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

let lastAsk = null;
const topicNow = () => $('input[name=topic]:checked')?.value || '';

async function ask(question, sentiment, overview) {
  lastAsk = [question, sentiment, overview];
  const submit = $('#ask-form button[type="submit"]');
  submit.disabled = true;
  document.querySelectorAll('.quick button').forEach((button) => { button.disabled = true; });
  show($('#result'), true);
  $('#result').setAttribute('aria-busy', 'true');
  show($('#res-loading'), true);
  show($('#res-error'), false);
  show($('#res-body'), false);
  try {
    const d = await api('/rag/query', {
      method: 'POST',
      body: JSON.stringify({ question, topic: topicNow(), sentiment, overview }),
    });
    $('#ans').textContent = d.answer;
    renderCites(d.citations);
    show($('#res-body'), true);
  } catch (e) {
    $('#res-error p').textContent = e.message;
    show($('#res-error'), true);
  } finally {
    submit.disabled = false;
    document.querySelectorAll('.quick button').forEach((button) => { button.disabled = false; });
    show($('#res-loading'), false);
    $('#result').setAttribute('aria-busy', 'false');
  }
}

function renderCites(cites) {
  const list = $('#cites');
  list.replaceChildren();
  const items = Array.isArray(cites) ? cites : [];
  $('#n-cite').textContent = '(' + items.length + ')';
  show($('#cites-empty'), items.length === 0);
  items.forEach((c) => {
    const li = $('#t-cite').content.cloneNode(true);
    li.querySelector('.ctext').textContent = c.text || '';
    li.querySelector('.dot').classList.add(SENT_CLASS[c.sentiment] || 'neu');
    li.querySelector('.cinfo').textContent =
      (SENT[c.sentiment] || 'Không rõ') + ' · ' +
      (TOPIC[c.topic] || 'Không rõ') + ' · ' + (c.id || 'không có mã') +
      (c.score === null || c.score === undefined ? '' : ' · độ giống ' + c.score);
    li.querySelector('.link-edit').addEventListener('click', () => editFeedback(c));
    li.querySelector('.link-del').addEventListener('click', (e) => askDelete(c.id, e.currentTarget.closest('li')));
    list.appendChild(li);
  });
}

async function editFeedback(cite) {
  const text = prompt('Chỉnh nội dung ý kiến:', cite.text || '');
  if (text === null) return;
  const topic = prompt('Chủ đề (lecturer, training_program, facility, other):', cite.topic || 'other');
  if (topic === null) return;
  const sentiment = prompt('Cảm xúc (positive, neutral, negative):', cite.sentiment || 'neutral');
  if (sentiment === null) return;
  try {
    await api('/feedbacks/' + encodeURIComponent(cite.id), {
      method: 'PUT',
      body: JSON.stringify({ text: text.trim(), topic: topic.trim(), sentiment: sentiment.trim() }),
    });
    await loadOverview();
  } catch (err) {
    $('#res-error p').textContent = err.message;
    show($('#res-error'), true);
  }
}

let pendingDelete = null;
function askDelete(id, li) { pendingDelete = { id, li }; $('#del-dialog').showModal(); }
$('#del-dialog').addEventListener('close', async (e) => {
  if (e.currentTarget.returnValue !== 'ok' || !pendingDelete) { pendingDelete = null; return; }
  const { id, li } = pendingDelete;
  pendingDelete = null;
  const deleteButton = $('#del-dialog button.danger');
  deleteButton.disabled = true;
  try {
    await api('/feedbacks/' + encodeURIComponent(id), { method: 'DELETE' });
    li.remove();
    $('#n-cite').textContent = '(' + $('#cites').children.length + ')';
    await loadOverview();
  } catch (err) {
    $('#res-error p').textContent = err.message;
    show($('#res-error'), true);
  } finally {
    deleteButton.disabled = false;
  }
});

$('#ask-form').addEventListener('submit', (e) => {
  e.preventDefault();
  const q = $('#q').value.trim();
  $('#q-error').textContent = q ? '' : 'Bạn hãy nhập câu hỏi trước nhé.';
  if (!q) { $('#q').focus(); return; }
  ask(q, $('#sent').value, false);
});

document.querySelectorAll('.quick button').forEach((b) => {
  b.addEventListener('click', () => {
    const t = topicNow();
    $('#q-error').textContent = '';
    ask(b.dataset.q + (t ? ' về ' + TOPIC[t].toLowerCase() : ''), b.dataset.s, true);
  });
});
$('#res-retry').addEventListener('click', () => lastAsk && ask(...lastAsk));

$('#add-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const msg = $('#add-msg');
  const text = $('#add-text').value.trim();
  const submit = $('#add-form button[type="submit"]');
  if (text.split(/\s+/).filter(Boolean).length < 3) {
    msg.textContent = 'Ý kiến cần ít nhất 3 từ.';
    $('#add-text').focus();
    return;
  }
  submit.disabled = true;
  try {
    const d = await api('/feedbacks', { method: 'POST', body: JSON.stringify({ text }) });
    msg.textContent = 'Đã phân tích: ' + (TOPIC[d.topic] || d.topic) + ' · ' + (SENT[d.sentiment] || d.sentiment) + '.';
    $('#add-text').value = '';
    await loadOverview();
  } catch (err) {
    msg.textContent = err.message;
  } finally {
    submit.disabled = false;
  }
});

$('#rec-btn').addEventListener('click', async () => {
  const out = $('#rec-out');
  $('#rec-btn').disabled = true;
  show(out, true);
  out.textContent = 'Đang tổng hợp khuyến nghị...';
  try {
    const d = await api('/recommendations', {
      method: 'POST',
      body: JSON.stringify({ topic: $('#rec-topic').value || null }),
    });
    out.textContent = d.answer;
    if (d.citations?.length) {
      out.textContent += '\n\nNguồn tham khảo:\n' +
        d.citations.map((c) => '[' + c.id + '] ' + c.text).join('\n');
    }
  } catch (err) {
    out.textContent = err.message;
  } finally {
    $('#rec-btn').disabled = false;
  }
});

$('#survey-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  const usefulness = $('input[name=usefulness]:checked')?.value;
  const easeOfUse = $('input[name=ease_of_use]:checked')?.value;
  const trust = $('input[name=trust]:checked')?.value;
  if (!usefulness || !easeOfUse || !trust) {
    $('#survey-msg').textContent = 'Vui lòng chọn đủ 3 mức đánh giá.';
    return;
  }
  try {
    await api('/survey', {
      method: 'POST',
      body: JSON.stringify({
        usefulness: Number(usefulness),
        ease_of_use: Number(easeOfUse),
        trust: Number(trust),
        comment: $('#survey-comment').value,
      }),
    });
    $('#survey-msg').textContent = 'Cảm ơn bạn đã hoàn thành khảo sát.';
    form.reset();
  } catch (err) {
    $('#survey-msg').textContent = err.message;
  }
});

window.addEventListener('hashchange', route);
route();
loadOverview();
