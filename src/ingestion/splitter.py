"""Recursive Character Text Splitter (không phụ thuộc LangChain).
Giữ nguyên các câu ngắn (như UIT-VSFC); chỉ chia đoạn khi văn bản dài hơn chunk_size.
"""


DEFAULT_SEPARATORS = ('\n\n', '\n', '. ', '! ', '? ', '; ', ', ', ' ')


def recursive_split(text, chunk_size=500, chunk_overlap=80, separators=DEFAULT_SEPARATORS):
    """Chia văn bản thành các đoạn <= chunk_size với phần chồng lặp chunk_overlap."""
    text = (text or '').strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    sep = ''
    for candidate in separators:
        if candidate in text:
            sep = candidate
            break

    parts = text.split(sep) if sep else list(text)
    chunks = []
    current = ''
    for part in parts:
        piece = (part if not current else (current + sep + part)) if sep else (current + part)
        if len(piece) <= chunk_size:
            current = piece
        else:
            if current:
                chunks.append(current.strip())
                overlap = current[-chunk_overlap:].lstrip() if chunk_overlap > 0 else ''
                current = (overlap + sep + part).strip() if (overlap and sep) else part.strip()
            else:
                # Một phần đơn lẻ vẫn vượt chunk_size: cắt cứng theo chunk_size.
                step = max(1, chunk_size - max(0, chunk_overlap))
                for start in range(0, len(part), step):
                    sub = part[start:start + chunk_size].strip()
                    if sub:
                        chunks.append(sub)
                current = ''
    if current.strip():
        chunks.append(current.strip())
    return chunks
