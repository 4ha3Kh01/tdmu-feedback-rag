# EduThinks (tdmu-feedback-rag)

Ứng dụng web phân tích ý kiến của người học, hỏi đáp và tạo khuyến nghị có dẫn chứng. Backend dùng Flask, ChromaDB và SQLite; giao diện gồm Tổng quan, Hỏi đáp, Khuyến nghị và Khảo sát.

## Cài và chạy (VS Code)
Yêu cầu Python 3.12 (khuyến nghị); Python 3.15 chưa tương thích với dependency `hnswlib` của ChromaDB.

### Windows
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m src.ingestion.prepare   # tải UIT-VSFC, chỉ cần làm một lần
python -m src.ingestion.index     # nạp dữ liệu vào ChromaDB
python -m src.api.app             # mở http://127.0.0.1:5000, hoặc bấm F5 trong VS Code
```

### macOS/Linux
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m src.ingestion.prepare
python -m src.ingestion.index
python -m src.api.app
```
- Bỏ qua bước `prepare` thì app dùng `data/processed/sample.csv`, gồm 35 câu tự soạn để chạy thử, không phải dữ liệu thật.
- Để bật AI, đổi tên `.env.example` thành `.env` và điền một trong các API key Anthropic, Gemini hoặc Groq; hoặc chạy Ollama local. Không có provider hoạt động thì ứng dụng chỉ hiển thị ý kiến truy hồi, không tự sinh khuyến nghị.
- Muốn nạp lại dữ liệu (ví dụ chuyển từ bản mẫu sang bản thật), xóa thư mục `chroma_db` rồi chạy lại bước `index`. Với embedder khác, thêm tên vào lệnh: `python -m src.ingestion.index e5`.

## Dùng giao diện
1. **Tổng quan**: xem số ý kiến và tỷ lệ cảm xúc theo từng chủ đề. Bấm vào một chủ đề để chuyển sang màn Hỏi AI với chủ đề đó. Nút «Nhờ AI tóm tắt» cho ra các điểm mạnh và điểm yếu.
2. **Hỏi đáp**: chọn chủ đề, hỏi bằng câu hỏi nhanh hoặc tự nhập; nguồn dẫn chứng hiển thị cùng phản hồi.
3. **Khuyến nghị**: tạo lưu ý học tập theo chủ đề, dựa trên ý kiến truy hồi.
4. **Khảo sát**: thu thập đánh giá Likert 1-5; quản trị có thể xuất CSV qua API.

## API
| Method | Endpoint | Việc |
|---|---|---|
| GET | `/api/v1/health` | Trạng thái, số ý kiến, AI bật hay tắt |
| GET | `/api/v1/analytics/summary?topic=&insights=1` | Thống kê cảm xúc theo chủ đề. Thêm `insights=1` để AI viết điểm mạnh, điểm yếu |
| POST | `/api/v1/rag/query` | `{question, topic?, sentiment?, top_k?, overview?}` trả về `{answer, refused, citations}` |
| POST | `/api/v1/feedbacks` | Tự phân loại và thêm ý kiến `{text}` |
| DELETE | `/api/v1/feedbacks/<id>` | Xóa một ý kiến |
| PUT | `/api/v1/feedbacks/<id>` | Chỉnh sửa nội dung, chủ đề hoặc cảm xúc |
| GET | `/api/v1/feedbacks` | Liệt kê ý kiến |
| GET | `/api/v1/admin/history` | Nhật ký thay đổi dữ liệu |
| POST | `/api/v1/recommendations` | Tạo khuyến nghị học tập có dẫn chứng theo chủ đề |
| POST | `/api/v1/survey` | Ghi phiếu khảo sát Likert 1-5 |
| GET | `/api/v1/survey/export` | Xuất dữ liệu khảo sát ra CSV (cần `ADMIN_TOKEN`) |

Khi `ADMIN_TOKEN` trong `.env` có giá trị, các API tạo/sửa/xóa và nhật ký yêu cầu header `X-Admin-Token`. Chưa cấu hình token thì project chạy ở chế độ demo nội bộ.
Ý kiến mới được phân loại cảm xúc/chủ đề tự động; có thể chỉnh nhãn thủ công qua API hoặc giao diện.

Với `overview: true` (dùng cho ba câu hỏi nhanh), hệ thống lấy mẫu ý kiến theo chủ đề và cảm xúc thay vì tìm theo nội dung câu hỏi. Lỗi từ AI trả về mã 502 với một thông báo ngắn.

## Chọn embedder
Mặc định `EMBEDDER=hash`: vector băm từ, chỉ khớp theo từ ngữ, chạy offline, dùng làm mốc so sánh. Muốn dùng embedding thật, cài `sentence-transformers`, đặt `EMBEDDER=e5` (hoặc `bge`, `minilm`) trong `.env`, xóa `chroma_db` rồi nạp lại.
Với embedder khác `hash`, bạn cần tự đặt `MIN_SCORE` trong `.env`. Hỏi thử vài câu lạc đề và vài câu đúng chủ đề, xem điểm «độ giống» cao nhất của mỗi nhóm rồi chọn ngưỡng nằm giữa.

## Provider AI
Hệ thống thử provider theo thứ tự Anthropic, Gemini, Groq và Ollama local:
- Google Gemini: điền `GEMINI_API_KEY` (có gói miễn phí tùy khu vực và hạn mức).
- Groq: điền `GROQ_API_KEY` để dùng model miễn phí qua API.
- Ollama: không cần API key; cài Ollama, chạy model rồi để `OLLAMA_MODEL`.
- Anthropic: điền `ANTHROPIC_API_KEY` nếu đã có tài khoản.

Không cấu hình provider nào thì ứng dụng vẫn chạy ở chế độ trả lời bằng các ý kiến gần nhất.

## Đánh giá (thư mục `eval/`, kết quả nằm trong `eval/results/`)
| Lệnh | Việc | Cần API key |
|---|---|---|
| `python -m eval.eval_classification` | Accuracy và F1 của cảm xúc, chủ đề trên khoảng 500 mẫu `test.csv`; so TF-IDF + LogReg (mốc) với LLM | Chỉ phần LLM |
| `python -m eval.eval_retrieval hash,e5` | Precision@k và Hit@k (k = 3 và 5) cho từng embedder, trên 30 câu trong phạm vi | Không |
| `python -m eval.eval_generation refusal` | Tỷ lệ từ chối đúng (8 câu ngoài phạm vi) và từ chối nhầm (30 câu trong phạm vi). Khi đã có key, lệnh này gọi LLM cho từng câu | Không |
| `python -m eval.eval_generation make` | Tạo `rating_sheet.csv` (RAG và LLM xáo thứ tự A/B) và `rating_key.csv` | Có |
| `python -m eval.eval_generation score f1.csv f2.csv f3.csv` | Điểm trung bình faith, rel, useful của RAG và LLM từ phiếu của 3 người chấm | Không |

Chấm mù: gửi `rating_sheet.csv` cho 3 người, mỗi người điền 6 cột điểm theo thang 1-5. Đừng gửi `rating_key.csv`.
`eval/questions.csv` mới là bản nháp. Nhóm cần đọc lại và sửa câu hỏi, nhãn kỳ vọng cho hợp lý trước khi lấy số liệu cho báo cáo.

## Trạng thái nghiên cứu
- Thư mục `data/processed/` hiện chỉ có `sample.csv` minh họa; UIT-VSFC chưa được tải vào workspace.
- `eval/results/` chưa có báo cáo số liệu. Các script đánh giá có sẵn nhưng cần chạy trên dữ liệu thật và được xem xét trước khi đưa kết quả vào báo cáo.
- Chưa xác minh các embedder `e5`, `bge`, `minilm`, LLM bên ngoài, hay Ollama trong môi trường này.
- Khảo sát hiện thu thập 3 tiêu chí cơ bản; nội dung cần được nhóm/giảng viên duyệt trước khi phát khảo sát chính thức.
- Phân tích khía cạnh (ABSA), từ khóa, biểu đồ xu hướng theo thời gian và phân quyền vai trò chi tiết chưa triển khai. ABSA là phần tùy chọn theo đề cương.
- LangChain không được dùng (TRD chỉ ghi là tùy chọn).
