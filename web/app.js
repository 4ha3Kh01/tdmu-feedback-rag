'use strict';

const TOPIC = {
  course_content: 'Nội dung học phần',
  teaching_method: 'Phương pháp giảng dạy',
  learning_materials: 'Học liệu',
  assessment: 'Kiểm tra đánh giá',
  facilities: 'Cơ sở vật chất',
  lecturer: 'Phương pháp giảng dạy',
  training_program: 'Nội dung học phần',
  facility: 'Cơ sở vật chất',
  other: 'Khác',
};
const LEGACY_TO_B44 = {
  lecturer: 'teaching_method',
  training_program: 'course_content',
  facility: 'facilities',
};
const SENT = { positive: 'Tích cực', neutral: 'Trung lập', negative: 'Tiêu cực' };
const SENT_CLASS = { positive: 'pos', neutral: 'neu', negative: 'neg' };
const SERVICE_LABELS = {
  connected: 'Đã kết nối',
  configured: 'Đã cấu hình',
  disconnected: 'Chưa kết nối',
};
const ROUTES = ['tong-quan', 'hoi-ai', 'khuyen-nghi', 'khao-sat', 'du-lieu'];
const $ = (selector, root = document) => root.querySelector(selector);
const show = (el, on) => { el.hidden = !on; };

async function api(path, options = {}) {
  const headers = {};
  if (!(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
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
  if (current === 'du-lieu') loadSystemStatus();
}

function fillBar(bar, counts) {
  const positive = Number(counts.positive) || 0;
  const neutral = Number(counts.neutral) || 0;
  const negative = Number(counts.negative) || 0;
  const total = positive + neutral + negative || 1;
  [['.pos', positive], ['.neu', neutral], ['.neg', negative]].forEach(([selector, count]) => {
    const segment = bar.querySelector(selector);
    segment.style.width = count * 100 / total + '%';
    segment.style.transform = 'scaleX(1)';
  });
  bar.setAttribute('aria-label', 'Tích cực ' + positive + ', trung lập ' + neutral + ', tiêu cực ' + negative);
}

function fillCourseSelects(courses) {
  ['#ask-course', '#rec-course'].forEach((sel) => {
    const el = $(sel);
    if (!el) return;
    const prev = el.value;
    el.replaceChildren();
    const allOpt = document.createElement('option');
    allOpt.value = '';
    allOpt.textContent = sel === '#ask-course' ? 'Mọi học phần' : 'Tất cả học phần';
    el.appendChild(allOpt);
    (courses || []).forEach((c) => {
      const opt = document.createElement('option');
      opt.value = typeof c === 'string' ? c : c.course_id;
      opt.textContent = typeof c === 'string' ? c : (c.course_id + ' - ' + c.course_name);
      el.appendChild(opt);
    });
    el.value = prev;
  });
}

async function loadOverview() {
  show($('#ov-loading'), true);
  ['#ov', '#ov-empty', '#ov-error'].forEach((id) => show($(id), false));
  try {
    const [d, h, courseRes] = await Promise.all([
      api('/analytics/summary'),
      api('/health'),
      api('/courses').catch(() => ({ courses: [] })),
    ]);
    $('#status').textContent = h.docs_count + ' ý kiến · AI ' + (h.ai ? 'sẵn sàng' : 'offline');
    if (d.total === 0) { show($('#ov-empty'), true); return; }
    $('#n-total').textContent = d.total;
    const pct = (k) => Math.round(d.sentiment[k] * 100 / d.total) + '%';
    const posPctEl = $('#n-pos-pct');
    if (posPctEl) posPctEl.textContent = pct('positive');
    const posSubEl = $('#n-pos-sub');
    if (posSubEl) posSubEl.textContent = d.sentiment.positive + ' / ' + d.total + ' phản hồi';
    const activeTopics = d.by_topic.filter((t) => (t.positive + t.neutral + t.negative) > 0).length;
    const topicsEl = $('#n-topics');
    if (topicsEl) topicsEl.textContent = activeTopics + ' / ' + d.by_topic.length;

    $('#shares').textContent = pct('positive') + ' tích cực · ' + pct('neutral') + ' trung lập · ' + pct('negative') + ' tiêu cực';
    fillBar($('#bar-all'), d.sentiment);
    const list = $('#topics');
    list.replaceChildren();
    d.by_topic.forEach((t) => {
      const row = $('#t-topic').content.cloneNode(true);
      row.querySelector('.tname').textContent = t.label || TOPIC[t.topic] || t.topic;
      row.querySelector('.tnum').textContent = t.positive + t.neutral + t.negative;
      fillBar(row.querySelector('.bar'), t);
      row.querySelector('a').addEventListener('click', () => {
        const radio = $('input[name=topic][value="' + t.topic + '"]');
        if (radio) radio.checked = true;
      });
      list.appendChild(row);
    });
    const combinedCourses = courseRes.courses?.length ? courseRes.courses : (d.courses || []);
    fillCourseSelects(combinedCourses);
    show($('#note'), d.total < 100);
    $('#note').textContent = 'Đang hiển thị bộ dữ liệu mẫu. Bạn có thể nhập tệp CSV chuẩn ở mục Dữ liệu hoặc nạp bộ UIT-VSFC.';
    show($('#ov'), true);
    loadExtraAnalytics();
  } catch (e) {
    $('#ov-error p').textContent = 'Không tải được số liệu: ' + e.message;
    show($('#ov-error'), true);
  } finally {
    show($('#ov-loading'), false);
  }
}
$('#ov-retry').addEventListener('click', loadOverview);

async function loadExtraAnalytics() {
  const wrap = $('#analytics-extra');
  if (!wrap) return;
  try {
    const ex = await api('/analytics/insights-extra');
    if (!ex || ex.total === 0) { show(wrap, false); return; }
    const kwBox = $('#kw-list');
    kwBox.replaceChildren();
    (ex.keywords || []).forEach((k) => {
      kwBox.appendChild(makeEl('span', 'kw-tag', k.keyword + ' (' + k.count + ')'));
    });

    const trBox = $('#trend-list');
    trBox.replaceChildren();
    (ex.trends || []).forEach((t) => {
      const row = makeEl('div', 'trend-row');
      row.appendChild(makeEl('span', 'trend-sem', t.semester));
      row.appendChild(makeEl('span', 'trend-val', t.total + ' · ' + t.positive_pct + '% tích cực · ' + t.negative_pct + '% tiêu cực'));
      trBox.appendChild(row);
    });

    const clBox = $('#cluster-list');
    clBox.replaceChildren();
    (ex.clusters || []).forEach((c) => {
      const card = makeEl('div', 'cluster-item');
      card.appendChild(makeEl('p', 'cluster-head', c.label + ' (' + c.count + ' ý kiến)'));
      const meta = 'Tích cực ' + c.sentiment.positive + ' · Trung lập ' + c.sentiment.neutral + ' · Tiêu cực ' + c.sentiment.negative;
      card.appendChild(makeEl('p', 'hint', meta));
      (c.samples || []).forEach((s) => {
        card.appendChild(makeEl('p', 'cluster-sample', '“' + s.text + '”'));
      });
      clBox.appendChild(card);
    });
    show(wrap, true);
  } catch {
    show(wrap, false);
  }
}

function makeEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

function appendInlineMarkdown(parent, text) {
  const pattern = /(\*\*.+?\*\*|__.+?__|`[^`]+`|\*[^*\n]+\*|_[^_\n]+_|\[[\w-]+\])/g;
  let position = 0;
  let match;
  while ((match = pattern.exec(text))) {
    if (match.index > position) parent.append(document.createTextNode(text.slice(position, match.index)));
    const token = match[0];
    let element;
    let content;
    if (token.startsWith('**') || token.startsWith('__')) {
      content = token.slice(2, -2);
      element = makeEl('strong', /^(?:Tóm tắt|Gợi ý|Lưu ý trước khi học|Cách chuẩn bị|Nguồn tham khảo)(?:\s*\([^)]*\))?:?$/i.test(content)
        ? 'formatted-label'
        : '', content);
      content = undefined;
    } else if (token.startsWith('`')) {
      element = document.createElement('code');
      content = token.slice(1, -1);
    } else if (token.startsWith('[')) {
      element = makeEl('span', 'formatted-citation', token.slice(1, -1));
    } else {
      element = document.createElement('em');
      content = token.slice(1, -1);
    }
    if (content !== undefined) element.textContent = content;
    parent.append(element);
    position = pattern.lastIndex;
  }
  if (position < text.length) parent.append(document.createTextNode(text.slice(position)));
}

function renderFormattedText(container, text) {
  container.replaceChildren();
  const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
  const headingLine = (line) => /^\s{0,3}#{1,3}\s+/.test(line);
  const orderedLine = (line) => /^\s*\d+[.)]\s+/.test(line);
  const unorderedLine = (line) => /^\s*[-*+]\s+/.test(line);
  const sourceLine = (line) => /^\s*\[[\w-]+\]\s+\S/.test(line);
  const specialLine = (line) => /^\s{0,3}(?:---+|___+|\*\*\*+)\s*$/.test(line) ||
    headingLine(line) ||
    orderedLine(line) || unorderedLine(line) || sourceLine(line);
  let index = 0;

  while (index < lines.length) {
    if (!lines[index].trim()) {
      index++;
      continue;
    }
    if (/^\s{0,3}(?:---+|___+|\*\*\*+)\s*$/.test(lines[index])) {
      container.append(document.createElement('hr'));
      index++;
      continue;
    }
    if (headingLine(lines[index])) {
      const match = lines[index].match(/^\s{0,3}(#{1,3})\s+(.+?)\s*#*\s*$/);
      const heading = makeEl(match[1].length < 3 ? 'h3' : 'h4', 'formatted-heading');
      appendInlineMarkdown(heading, match[2]);
      container.append(heading);
      index++;
      continue;
    }
    if (orderedLine(lines[index]) || unorderedLine(lines[index]) || sourceLine(lines[index])) {
      const ordered = orderedLine(lines[index]);
      const list = document.createElement(ordered ? 'ol' : 'ul');
      list.className = sourceLine(lines[index]) && !ordered && !unorderedLine(lines[index])
        ? 'formatted-sources'
        : '';
      while (index < lines.length) {
        const line = lines[index];
        const isItem = ordered ? orderedLine(line) : unorderedLine(line) || sourceLine(line);
        if (!isItem) break;
        const item = document.createElement('li');
        appendInlineMarkdown(item, line.replace(ordered
          ? /^\s*\d+[.)]\s+/
          : sourceLine(line) && !unorderedLine(line) ? /^\s*/ : /^\s*[-*+]\s+/, ''));
        list.append(item);
        index++;
      }
      container.append(list);
      continue;
    }

    const paragraph = document.createElement('p');
    const paragraphLines = [];
    while (index < lines.length && lines[index].trim() && !specialLine(lines[index])) {
      paragraphLines.push(lines[index]);
      index++;
    }
    paragraphLines.forEach((line, lineIndex) => {
      if (lineIndex) paragraph.append(document.createElement('br'));
      const label = line.match(/^\s*(Tóm tắt|Gợi ý|Lưu ý trước khi học|Cách chuẩn bị|Nguồn tham khảo)\s*:\s*/i);
      if (label) {
        const strong = makeEl('strong', 'formatted-label', label[1] + ':');
        paragraph.append(strong);
        appendInlineMarkdown(paragraph, line.slice(label[0].length));
      } else {
        appendInlineMarkdown(paragraph, line);
      }
    });
    container.append(paragraph);
  }
}

async function loadSystemStatus() {
  const box = $('#sys-status');
  if (!box) return;
  try {
    const s = await api('/system/status');
    box.replaceChildren();

    const metrics = makeEl('div', 'status-metrics');
    [
      ['Đã lập chỉ mục', String(s.index.indexedFeedback)],
      ['Chờ xử lý', String(s.index.pendingFeedback)],
      ['Embedder', s.config.embedder],
      ['Top-k', String(s.config.top_k)],
      ['Mô hình LLM', s.config.llm_model],
    ].forEach(([label, val]) => {
      const m = makeEl('div', 'status-metric');
      m.appendChild(makeEl('p', 'status-metric-label', label));
      m.appendChild(makeEl('p', 'status-metric-value', val));
      metrics.appendChild(m);
    });
    box.appendChild(metrics);

    const grid = makeEl('div', 'service-grid');
    (s.services || []).forEach((svc) => {
      const card = makeEl('div', 'service-item');
      const head = makeEl('div', 'service-head');
      head.appendChild(makeEl('span', 'service-name', svc.name));
      const badge = makeEl('span', 'service-badge ' + svc.status, SERVICE_LABELS[svc.status] || svc.status);
      head.appendChild(badge);
      card.appendChild(head);
      card.appendChild(makeEl('p', 'service-detail', svc.detail || ''));
      grid.appendChild(card);
    });
    box.appendChild(grid);

    const meta = makeEl('p', 'hint', 'Truy xuất: ' + s.retrieval.label);
    meta.style.margin = '1.1rem 0 0';
    meta.style.fontSize = '0.82rem';
    box.appendChild(meta);
  } catch (err) {
    box.textContent = 'Không tải được trạng thái: ' + err.message;
  }
}

$('#ins-btn').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  if (btn.disabled) return;
  btn.disabled = true;
  $('#ins-out').textContent = 'Đang tổng hợp...';
  try {
    const d = await api('/analytics/summary?insights=1');
    renderFormattedText($('#ins-out'), d.insights || 'AI chưa bật. Điền GEMINI_API_KEY, GROQ_API_KEY, ANTHROPIC_API_KEY hoặc chạy Ollama rồi thử lại.');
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
    const courseId = $('#ask-course')?.value || '';
    const d = await api('/rag/query', {
      method: 'POST',
      body: JSON.stringify({ question, topic: topicNow(), sentiment, overview, course_id: courseId || undefined }),
    });
    renderFormattedText($('#ans'), d.answer);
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
    li.querySelector('.ctext').textContent = c.text || c.content || '';
    li.querySelector('.dot').classList.add(SENT_CLASS[c.sentiment] || 'neu');
    const courseTag = c.course_id ? ' · ' + c.course_id : '';
    li.querySelector('.cinfo').textContent =
      (SENT[c.sentiment] || 'Không rõ') + ' · ' +
      (TOPIC[c.topic] || 'Không rõ') + courseTag + ' · ' + (c.id || 'không có mã') +
      (c.score === null || c.score === undefined ? '' : ' · độ giống ' + c.score);
    li.querySelector('.link-edit').addEventListener('click', () => openEdit(c));
    li.querySelector('.link-del').addEventListener('click', (e) => askDelete(c.id, e.currentTarget.closest('li')));
    list.appendChild(li);
  });
}

let pendingEdit = null;
function openEdit(cite) {
  pendingEdit = cite;
  $('#edit-text').value = cite.text || cite.content || '';
  $('#edit-topic').value = LEGACY_TO_B44[cite.topic] || cite.topic || 'other';
  $('#edit-sentiment').value = cite.sentiment || 'neutral';
  $('#edit-dialog').showModal();
}
$('#edit-cancel').addEventListener('click', () => {
  pendingEdit = null;
  $('#edit-dialog').close();
});
$('#edit-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  if (!pendingEdit) return;
  const cite = pendingEdit;
  try {
    await api('/feedbacks/' + encodeURIComponent(cite.id), {
      method: 'PUT',
      body: JSON.stringify({
        text: $('#edit-text').value.trim(),
        topic: $('#edit-topic').value,
        sentiment: $('#edit-sentiment').value,
        anonymize: true,
      }),
    });
    pendingEdit = null;
    $('#edit-dialog').close();
    await loadOverview();
    if (lastAsk) await ask(...lastAsk);
  } catch (err) {
    $('#res-error p').textContent = err.message;
    show($('#res-error'), true);
  }
});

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
    ask(b.dataset.q + (t ? ' về ' + (TOPIC[t] || t).toLowerCase() : ''), b.dataset.s, true);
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
    const d = await api('/feedbacks', {
      method: 'POST',
      body: JSON.stringify({
        text,
        course_id: $('#add-course-id')?.value.trim() || '',
        course_name: $('#add-course-name')?.value.trim() || '',
        semester: $('#add-semester')?.value.trim() || '',
        anonymize: Boolean($('#add-anonymize')?.checked),
      }),
    });
    const redNote = d.redactionCount ? ' (đã ẩn ' + d.redactionCount + ' thông tin nhạy cảm)' : '';
    msg.textContent = 'Đã phân tích: ' + (TOPIC[d.topic] || d.topic) + ' · ' + (SENT[d.sentiment] || d.sentiment) + redNote + '.';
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
      body: JSON.stringify({
        topic: $('#rec-topic').value || null,
        course_id: $('#rec-course')?.value || null,
        study_style: $('#rec-style')?.value || null,
      }),
    });
    let answer = d.answer || '';
    if (d.citations?.length) {
      answer += '\n\nNguồn tham khảo:\n' +
        d.citations.map((c) => '[' + c.id + '] ' + (c.text || c.content)).join('\n');
    }
    renderFormattedText(out, answer);
  } catch (err) {
    out.textContent = err.message;
  } finally {
    $('#rec-btn').disabled = false;
  }
});

$('#survey-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  const pick = (name) => $('input[name=' + name + ']:checked')?.value;
  const u = pick('usefulness_score');
  const ease = pick('usability_score');
  const trust = pick('trust_score');
  const clarity = pick('evidence_clarity_score');
  const rel = pick('recommendation_relevance_score');
  if (!u || !ease || !trust || !clarity || !rel) {
    $('#survey-msg').textContent = 'Vui lòng chọn đủ 5 mức đánh giá.';
    return;
  }
  try {
    await api('/survey', {
      method: 'POST',
      body: JSON.stringify({
        usefulness_score: Number(u),
        usability_score: Number(ease),
        trust_score: Number(trust),
        evidence_clarity_score: Number(clarity),
        recommendation_relevance_score: Number(rel),
        comments: $('#survey-comment').value,
      }),
    });
    $('#survey-msg').textContent = 'Cảm ơn bạn đã hoàn thành khảo sát.';
    form.reset();
  } catch (err) {
    $('#survey-msg').textContent = err.message;
  }
});

$('#import-form')?.addEventListener('submit', async (e) => {
  e.preventDefault();
  const fileInput = $('#import-file');
  const msg = $('#import-msg');
  if (!fileInput.files?.length) {
    msg.textContent = 'Vui lòng chọn tệp CSV trước khi nhập.';
    return;
  }
  const fd = new FormData();
  fd.append('file', fileInput.files[0]);
  try {
    const res = await api('/feedbacks/import', { method: 'POST', body: fd });
    msg.textContent = 'Đã nhập ' + res.imported_count + ' phản hồi, bỏ qua ' + res.skipped_count +
      ' dòng, ẩn danh ' + res.redactionCount + ' thông tin nhạy cảm.';
    fileInput.value = '';
    await loadOverview();
    await loadSystemStatus();
  } catch (err) {
    msg.textContent = err.message;
  }
});

$('#token-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const value = $('#admin-token').value.trim();
  const button = $('#token-form button[type="submit"]');
  const msg = $('#token-msg');
  if (!value) {
    localStorage.removeItem('eduthinks.admin_token');
    msg.textContent = 'Đã xóa mã quản trị.';
    return;
  }

  button.disabled = true;
  msg.textContent = 'Đang kiểm tra mã quản trị...';
  try {
    const res = await fetch('/api/v1/admin/token/validate', {
      headers: { 'X-Admin-Token': value },
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 403) throw new Error('Mã quản trị không đúng.');
    if (!res.ok) throw new Error(data.error || 'Không thể kiểm tra mã quản trị (mã ' + res.status + ')');
    localStorage.setItem('eduthinks.admin_token', value);
    $('#admin-token').value = '';
    msg.textContent = 'Mã quản trị chính xác. Đã lưu.';
  } catch (err) {
    msg.textContent = err.message || 'Không thể kiểm tra mã quản trị.';
  } finally {
    button.disabled = false;
  }
});

// Liên kết tải tệp không gửi được header, nên tải bằng fetch kèm mã quản trị.
document.querySelectorAll('a[href^="/api/v1/feedbacks/export"]').forEach((a) => {
  a.addEventListener('click', async (e) => {
    e.preventDefault();
    const token = localStorage.getItem('eduthinks.admin_token') || '';
    try {
      const res = await fetch(a.getAttribute('href'), { headers: token ? { 'X-Admin-Token': token } : {} });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || 'Không tải được tệp');
      const link = document.createElement('a');
      link.href = URL.createObjectURL(await res.blob());
      link.download = (res.headers.get('Content-Disposition') || '').split('filename=')[1] || 'export.csv';
      link.click();
      URL.revokeObjectURL(link.href);
    } catch (err) {
      $('#token-msg').textContent = err.message;
    }
  });
});

document.querySelectorAll('[data-route]').forEach((a) => {
  a.addEventListener('click', (e) => {
    e.preventDefault();
    const target = '#/' + a.dataset.route;
    if (location.hash !== target) location.hash = target;
    else route();
  });
});

window.addEventListener('hashchange', route);
route();
loadOverview();
