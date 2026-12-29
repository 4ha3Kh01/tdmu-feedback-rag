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
| GET | `/api/v1/health` | Trạng thái, số ý kiến, AI bật hay tắt, thông tin kết nối Base44 |
| GET | `/api/v1/system/status` | Trạng thái dịch vụ/RAG tương thích với `AiStatusPanel` trên Base44 |
| GET | `/api/v1/schema` | Từ điển 6 chủ đề, cảm xúc, nguồn, trạng thái xác minh và cột CSV Base44 |
| GET | `/api/v1/analytics/summary?topic=&course_id=&semester=&insights=1` | Thống kê cảm xúc theo 6 chủ đề Base44 và 4 chủ đề cũ. Thêm `insights=1` để AI viết điểm mạnh, điểm yếu |
| POST | `/api/v1/rag/query` | `{question|query, topic?, sentiment?, course_id?, semester?, filters?, mode?, history?, conversation_id?, top_k?, overview?}` trả về `{answer, refused, citations, mode}` |
| POST | `/api/v1/rag/rate` | Đánh giá câu trả lời AI (`up/down/helpful/unhelpful`) |
| GET/POST/DELETE | `/api/v1/conversations` | Quản lý lịch sử hội thoại trợ lý AI |
| POST | `/api/v1/feedbacks` | Tự phân loại, tùy chọn `anonymize: true` và thêm ý kiến `{text|content, course_id?, course_name?, semester?, source?, aspect?}` |
| POST | `/api/v1/feedbacks/anonymize` | Xem trước kết quả ẩn danh email, SĐT, URL, mã định danh |
| POST | `/api/v1/feedbacks/import` | Nhập CSV theo lược đồ Base44 (`feedback_id,content,course_id,...`) hoặc định dạng cũ |
| GET | `/api/v1/feedbacks/export` | Xuất CSV chuẩn Base44 (`?template=1` tải file mẫu, `?format=legacy` xuất chuẩn cũ) |
| POST | `/api/v1/feedbacks/batch-delete` | Xóa hàng loạt `{ids: [...]}` |
| DELETE | `/api/v1/feedbacks/<id>` | Xóa một ý kiến |
| PUT | `/api/v1/feedbacks/<id>` | Chỉnh sửa nội dung, chủ đề, cảm xúc, thông tin học phần hoặc trạng thái xác minh |
| GET | `/api/v1/feedbacks` | Liệt kê và lọc ý kiến (`topic`, `sentiment`, `course_id`, `semester`, `source`, `q`, `sort`) |
| GET/POST/PUT/DELETE | `/api/v1/courses` | Quản lý danh sách học phần |
| GET | `/api/v1/admin/history` | Nhật ký thay đổi dữ liệu |
| GET/POST/PUT | `/api/v1/recommendations` | Tạo, lưu và cập nhật khuyến nghị học tập theo chủ đề, học phần, phong cách học |
| GET/POST/PUT | `/api/v1/survey` | Ghi và xem khảo sát (hỗ trợ cả 3 tiêu chí cũ và 5 tiêu chí Base44 EduThinks) |
| GET | `/api/v1/survey/export` | Xuất dữ liệu khảo sát ra CSV (cần `ADMIN_TOKEN` nếu đã cấu hình) |

## Tích hợp với https://smart-edu-insights.base44.app/
- CORS mặc định cho phép `https://smart-edu-insights.base44.app` (chỉnh trong `CORS_ORIGINS` của `.env`, xem `.env.example`).
- Ánh xạ hai chiều giữa 4 nhãn cũ UIT-VSFC (`lecturer`, `training_program`, `facility`, `other`) và 6 chủ đề Base44 (`course_content`, `teaching_method`, `learning_materials`, `assessment`, `facilities`, `other`).
- Trang web Base44 chạy độc lập phía server functions sau màn hình đăng nhập nên không tự động gọi `127.0.0.1:5000`; để đồng bộ dữ liệu ngay lập tức, dùng nút **Xuất CSV (chuẩn Base44)** / **Nhập CSV** ở mục **Dữ liệu**, hoặc triển khai backend Flask ra URL HTTPS public rồi cấu hình Base44 gọi API này.
- Lưu ý: nếu thư mục `chroma_db` cũ gây lỗi `KeyError: '_type'` do lệch phiên bản ChromaDB, hãy xóa `chroma_db` rồi chạy `python -m src.ingestion.index`.

Khi `ADMIN_TOKEN` trong `.env` có giá trị, các thao tác sau yêu cầu header `X-Admin-Token` (hoặc `Authorization: Bearer <token>`): tạo/sửa/xóa/nhập/xuất/liệt kê ý kiến, quản lý học phần, nhật ký, xem và xuất khảo sát, lịch sử hội thoại. Trên web, nhập mã ở mục **Đồng bộ dữ liệu**.

Vẫn công khai cho sinh viên: thống kê (gồm tóm tắt AI), hỏi đáp, tạo khuyến nghị (chỉ được lưu khi có mã), đánh giá câu trả lời và gửi khảo sát. Các API gọi AI chưa giới hạn tần suất.

Chưa cấu hình token thì project chạy ở chế độ demo nội bộ, không dùng để mở ra internet.

Ẩn danh bắt email, số điện thoại, liên kết, chuỗi số dài và họ tên khi tự giới thiệu ("em tên là ..."). Các tên người nhắc theo cách khác **chưa** được ẩn.

Nhập CSV bỏ qua mã hoặc nội dung đã có. Muốn cập nhật theo mã, gọi `/api/v1/feedbacks/import?overwrite=1`.
Ý kiến mới được phân loại cảm xúc/chủ đề tự động (hỗ trợ Anthropic, Gemini, Groq, Ollama và fallback offline); có thể chỉnh nhãn thủ công qua API hoặc giao diện.

Với `overview: true` (dùng cho ba câu hỏi nhanh), hệ thống lấy mẫu ý kiến theo chủ đề và cảm xúc thay vì tìm theo nội dung câu hỏi. Lỗi từ AI trả về mã 502 với một thông báo ngắn.

## Nâng cấp từ bản cũ
- Xóa thư mục `chroma_db` cũ rồi chạy `python -m src.ingestion.index`.
- Nếu đã có `.env`, sửa tên model: `LLM_MODEL=claude-haiku-5-5`, `GEMINI_MODEL=gemini-3.6-flash`, `GROQ_MODEL=openai/gpt-oss-120b`.
- `data/feedback.db` có thể còn phiếu khảo sát chạy thử. Trước khi lấy số liệu, sao lưu tệp rồi chạy: `python -c "from src import database as d; d.connect().execute('DELETE FROM user_survey'); d.connect().commit()"`.

## Truy hồi
Mỗi ý kiến là một đoạn (không chia nhỏ). Hệ thống lấy `CANDIDATE_POOL` ý kiến gần nhất, cộng điểm trùng từ khóa, rồi giữ `TOP_K`. Ngưỡng `MIN_SCORE` so với độ giống cosine trước khi cộng điểm.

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
| `python -m eval.calibrate_threshold e5` | Gợi ý `MIN_SCORE` cho embedder, kiểm tra trên nửa câu hỏi để riêng | Không |
| `python -m eval.eval_generation make` | Tạo `rating_sheet.csv` (RAG và LLM xáo thứ tự A/B) và `rating_key.csv` | Có |
| `python -m eval.eval_generation score f1.csv f2.csv f3.csv` | Điểm trung bình faith, rel, useful của RAG và LLM từ phiếu của 3 người chấm | Không |

Chấm mù: gửi `rating_sheet.csv` cho 3 người, mỗi người điền 6 cột điểm theo thang 1-5. Đừng gửi `rating_key.csv`.
`eval/questions.csv` mới là bản nháp. Nhóm cần đọc lại và sửa câu hỏi, nhãn kỳ vọng cho hợp lý trước khi lấy số liệu cho báo cáo.

## Trạng thái nghiên cứu
- Thư mục `data/processed/` hiện chỉ có `sample.csv` minh họa; UIT-VSFC chưa được tải vào workspace.
- `eval/results/` chưa có báo cáo số liệu. Các script đánh giá có sẵn nhưng cần chạy trên dữ liệu thật và được xem xét trước khi đưa kết quả vào báo cáo.
- Chưa xác minh các embedder `e5`, `bge`, `minilm`, LLM bên ngoài, hay Ollama trong môi trường này.
- Khảo sát thu thập 5 tiêu chí; nội dung cần được nhóm/giảng viên duyệt trước khi phát khảo sát chính thức.
- Phân tích khía cạnh (ABSA), từ khóa, biểu đồ xu hướng theo thời gian và phân quyền vai trò chi tiết chưa triển khai. ABSA là phần tùy chọn theo đề cương.
- LangChain không được dùng (TRD chỉ ghi là tùy chọn).
