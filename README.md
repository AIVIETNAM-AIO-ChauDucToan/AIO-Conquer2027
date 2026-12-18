# Student Feedback Analyser

Phân loại phản hồi của học viên (tiếng Việt, có xen tiếng Anh) theo **cảm xúc** và **chủ đề**, rồi tổng hợp lên dashboard để đội vận hành AIO biết nên đọc và xử lý ý kiến nào trước. Đồ án của nhóm **Bá Khí 2027**, AIO Conquer 2027.

**Bản demo:** <https://aio2027.quihuynh.com/>

| Vai trò | Email | Mật khẩu |
| --- | --- | --- |
| Quản trị viên | `admin@example.com` | `admin1234` |
| Học viên | `user@example.com` | `user1234` |

![Dashboard](docs/images/dashboard.png)

## Bài toán

| | |
| --- | --- |
| Người dùng | Đội vận hành khóa học (quản trị viên) và học viên gửi phản hồi |
| Input | Một câu phản hồi, hoặc file CSV nhiều phản hồi |
| Output | Cảm xúc (`negative`, `neutral`, `positive`), chủ đề (`lecturer`, `curriculum`, `facility`, `others`), điểm tin cậy và từ khóa |
| Dữ liệu huấn luyện | [UIT-VSFC](https://huggingface.co/datasets/uitnlp/vietnamese_students_feedback), khoảng 16.000 câu do người gán nhãn |

## Kết quả

Macro-F1 trên tập test UIT-VSFC (3.166 câu), lấy từ [`notebooks/pipeline.ipynb`](notebooks/pipeline.ipynb):

| Model | Cảm xúc | Chủ đề |
| --- | --- | --- |
| Bag-of-Words + Linear SVC | **0.754** | **0.746** |
| Baseline từ khóa (chọn bằng chi-square) | 0.648 | 0.597 |

Lưu ý khi đọc kết quả:

- Lớp `neutral` (F1 0.430) và `others` (F1 0.469) còn yếu.
- Dữ liệu huấn luyện là phản hồi của sinh viên đại học, chưa được đo trên phản hồi thật của AIO.
- Dịch vụ `ai` bọc Linear SVC trong `CalibratedClassifierCV` để có xác suất, nên dự đoán của app có thể lệch nhẹ so với số trong notebook.
- App chưa tự học lại từ nhãn do quản trị viên sửa.

## Kiến trúc

Streamlit (`app/`) → FastAPI (`backend/`) → dịch vụ AI (`ai/`), dữ liệu lưu trong PostgreSQL. Model dùng scikit-learn, kèm một TextCNN viết bằng PyTorch.

| Thư mục | Nội dung |
| --- | --- |
| [`app/`](app/README.md) | Dashboard Streamlit |
| [`backend/`](backend/README.md) | API, đăng nhập, lưu phản hồi |
| [`ai/`](ai/README.md) | Tiền xử lý, huấn luyện và dự đoán |
| [`db/`](db/README.md) | Schema PostgreSQL |
| [`notebooks/`](notebooks/README.md) | Thí nghiệm, so sánh model, đánh giá |

## Chạy trên máy của bạn

Cần [Docker](https://docs.docker.com/get-docker/) đang chạy, [just](https://just.systems/man/en/packages.html), OpenSSL và kết nối internet. Trên Windows, chạy các lệnh trong [WSL](https://learn.microsoft.com/windows/wsl/install).

```sh
git clone https://github.com/AIVIETNAM-AIO-ChauDucToan/AIO-Conquer2027.git
cd AIO-Conquer2027
just run
```

Không cần chuẩn bị dữ liệu hay model. Lần chạy đầu, lệnh này:

1. Build các image Docker.
2. Tải UIT-VSFC từ Hugging Face và train `tfidf_linear_svc`, `bow_linear_svc`.
3. Tạo database, nạp tập test vào dashboard và phân tích sẵn.
4. Khởi động API và giao diện.

Lần đầu mất nhiều thời gian vì phải tải thư viện. Các lần sau dùng lại image, model và dữ liệu đã có.

Mở <http://127.0.0.1:4173/> để dùng dashboard, <http://127.0.0.1:8000/docs> để xem API. Nhấn Ctrl+C để dừng. Đổi cổng bằng `API_PORT`, `UI_PORT`, `AI_PORT`, `DB_PORT` trong `.env` (xem [`.env.example`](.env.example)).

Tài khoản demo ở trên chỉ dành cho thử nghiệm. Đổi mật khẩu trước khi triển khai thật.

### Tùy chọn

- **Dùng CSV riêng:** đặt `test.csv` vào `dataset/raw_split` hoặc trỏ `DEMO_DATASET_DIR` tới thư mục chứa nó. Định dạng xem [hướng dẫn seed](backend/README.md#demo-feedback-seed).
- **Train thêm model:** xem [`ai/README.md`](ai/README.md).
- **Chạy lại thí nghiệm:** xem [`notebooks/README.md`](notebooks/README.md).

## Phát triển

| Lệnh | Công dụng |
| --- | --- |
| `just` | Liệt kê các lệnh |
| `just setup` | Cài dependency đã khóa phiên bản |
| `just run` | Build và chạy toàn bộ hệ thống bằng Docker |
| `just ui` / `just api` | Chạy riêng giao diện hoặc API |
| `just db` / `just db-down` | Bật PostgreSQL, hoặc tắt các service Docker |
| `just migrate` / `just migrate-status` | Áp dụng hoặc kiểm tra migration |
| `just seed` | Nạp phản hồi mẫu |
| `just test` / `just test-ui` | Test backend (cần `TEST_DATABASE_URL`) và giao diện |
| `just lint` / `just format` | Kiểm tra hoặc định dạng code backend |

Phiên bản uv nằm trong `.uv-version`, Python trong `.python-version` và dependency trong `uv.lock` của từng module.

## Nhóm Bá Khí 2027

- Huỳnh Lê Diễm Quí
- Hồ Việt Bảo Long
- Châu Đức Toàn
- Trương Thành Long
- Hồ Đinh Gia Bảo

Quy ước commit và review xem [RULES.md](RULES.md). Mọi thay đổi vào `main` đều qua pull request được thành viên khác duyệt.

## License

GNU Affero General Public License v3 (AGPLv3), xem [LICENSE](LICENSE).
