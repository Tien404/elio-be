# ELIO Backend

Python 3.12+ · FastAPI · MySQL 8.4 · PyMySQL.

Backend cho hệ thống quản lý học tập ELIO: tài khoản và phân quyền, học phần và lớp học,
đội ngũ giảng dạy, học liệu, bài tập cá nhân/nhóm, chấm điểm, quiz, thông báo và tiến độ học tập.

## Chuẩn bị

Cài Python 3.12+, Git và Docker với Compose v2. Khởi động Docker trước khi tạo database.
Từ checkout sạch của repo backend, chạy các lệnh sau ở thư mục chứa `pyproject.toml`. Chép `.env.example` một lần khi thiết lập mới và giữ file local khi đã cấu hình.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.lock.txt
python -m pip install --no-deps --no-build-isolation -e .
cp .env.example .env
```

Windows PowerShell: dùng `py -3.12 -m venv .venv`, `.venv\Scripts\Activate.ps1` và `Copy-Item .env.example .env`.

## Database

```sh
docker compose up -d --wait
python -m scripts.migrate
python -m scripts.seed
python -m scripts.check_database
```

Compose chạy MySQL tại `127.0.0.1:3307`, lưu dữ liệu trong volume `mysql_data`.
Mỗi thành viên chạy database riêng; chia sẻ cấu trúc và dữ liệu mẫu bằng migrations/seed trong Git.

| Biến trong `.env`                | Giá trị lấy ở đâu                                                               |
| -------------------------------- | ------------------------------------------------------------------------------- |
| `MYSQL_PASSWORD`                 | Tự đặt mật khẩu cho user MySQL `elio`; Compose dùng khi tạo volume lần đầu      |
| `MYSQL_ROOT_PASSWORD`            | Tự đặt mật khẩu quản trị MySQL; Compose dùng khi tạo volume lần đầu             |
| `ELIO_DATABASE_URL`              | `mysql://elio:MẬT_KHẨU@127.0.0.1:3307/elio_dev`; mật khẩu khớp `MYSQL_PASSWORD` |
| `ELIO_PRIVATE_FILES_DIR`         | Thư mục lưu file tải lên trên máy chạy backend, mặc định `./data/private`       |
| `ELIO_SELF_REGISTRATION_ENABLED` | Bật/tắt tự đăng ký tài khoản sinh viên, mặc định `false`                        |

Nếu mật khẩu trong URL chứa `@`, `#`, `:`, `/` hoặc `%`, URL-encode phần mật khẩu.
Đổi biến mật khẩu sau khi volume đã tạo không tự đổi mật khẩu bên trong MySQL.
Không commit `.env` hoặc dữ liệu private. Backend dùng PyMySQL, không cần ODBC.

`python -m scripts.migrate` áp dụng các file `sql/migrations` theo thứ tự và bỏ qua migration đã ghi nhận.
Với database đã có dữ liệu, sao lưu trước khi nâng cấp rồi chạy cùng lệnh migrate; không cần xóa schema.
MySQL DDL không rollback toàn bộ migration; nếu áp dụng bị lỗi, kiểm tra schema trước khi chạy tiếp.

| Tài khoản mẫu        | Mật khẩu khi tạo mới |
| -------------------- | -------------------- |
| `admin@gmail.com`    | `12345678`           |
| `teacher@gmail.com`  | `12345678`           |
| `student@gmail.com`  | `12345678`           |
| `teacher2@gmail.com` | `12345678`           |
| `student2@gmail.com` | `12345678`           |

Seed tạo bốn lớp Open (CS1001, CS2001, CS2002, CS2003), học liệu TEXT và bài tập có hạn nộp tương đối với ngày tạo. Join codes lần lượt: `ELIO26`, `SQL261`, `WEB261`, `TST261`. Chạy lại seed giữ nguyên dữ liệu và mật khẩu hiện có.
Các tài khoản/mật khẩu này chỉ dùng cho dev local.

## Chạy API

```sh
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Swagger: http://127.0.0.1:8000/docs . Kiểm tra kết nối/schema: http://127.0.0.1:8000/health/ready .
Frontend chạy riêng tại `http://localhost:5173`, proxy `/api` sang backend.
API giữ session cookie và CSRF; các phiên bản ghi dùng contract trong Swagger.

Dừng database bằng `docker compose stop`; chạy lại bằng `docker compose start`.
`docker compose down` giữ volume; **`docker compose down -v` xóa dữ liệu database**.

## Kiểm tra

```sh
ruff check .
ruff format --check .
```

```sh
docker run -d --name elio-mysql-test -p 127.0.0.1:13307:3306 -e MYSQL_ROOT_PASSWORD=elio_test_root -e MYSQL_DATABASE=elio_test -e MYSQL_USER=elio_test -e MYSQL_PASSWORD=elio_test_password mysql:8.4
```

Chờ container nhận kết nối, rồi chạy dưới đây trong terminal test. Hai DSN cùng trỏ database test. Thư mục tạm dùng riêng cho lượt chạy.

```sh
export ELIO_ENVIRONMENT=test
export ELIO_DATABASE_URL='mysql://elio_test:elio_test_password@127.0.0.1:13307/elio_test'
export ELIO_TEST_DATABASE_URL="$ELIO_DATABASE_URL"
test_storage="$(mktemp -d)"
export ELIO_PRIVATE_FILES_DIR="$test_storage/private"
export ELIO_CREDENTIAL_OUTBOX_DIR="$test_storage/outbox"
python -m scripts.migrate
python -m pytest -q -rs --tb=short
```

Với PowerShell, dùng `$env:TÊN_BIẾN='giá_trị'` để đặt biến và dùng thư mục tạm riêng.

## Tác vụ nền

Chạy định kỳ các lệnh sau bằng cùng cấu hình database và thư mục tệp riêng của API,
ví dụ mỗi phút. Mỗi lần xử lý một batch; gọi tiếp nếu còn dữ liệu chờ xử lý.

```sh
python -m app.worker --process-quizzes
python -m app.worker --cleanup-staging
```

Worker quiz chốt các lượt làm hết giờ, công bố điểm theo cấu hình của quiz và gửi thông báo
vào inbox. Nếu snapshot câu hỏi không thể chấm, kết quả báo `GRADING_ERROR` thay vì gán điểm 0.
Worker staging xóa các tệp tải lên đã hết hạn nhưng chưa được gắn vào nội dung hoặc bài nộp.

## API contract

Swagger mô tả request, response và quyền truy cập của các endpoint. Bản OpenAPI trong
[app/contracts/openapi.json](app/contracts/openapi.json) và danh mục thao tác trong
[app/contracts/catalog.json](app/contracts/catalog.json) được xuất từ các route đang chạy:

```sh
python -m scripts.export_openapi
```

Chạy lệnh này khi thay đổi contract API. Bộ test đối chiếu tài liệu đã xuất với schema runtime. Có thể kiểm tra file sinh ra bằng `git diff --exit-code -- app/contracts/openapi.json app/contracts/catalog.json` khi checkout sạch.

Phiên đăng nhập dùng cookie và CSRF token. Các thao tác có kiểm soát phiên bản dùng `If-Match`;
xác nhận nộp bài dùng `Idempotency-Key` để có thể thử lại hoặc tra biên nhận khi mất phản hồi.
Tùy chọn tự đăng ký được công bố qua `/api/v1/auth/options` để frontend hiển thị chức năng phù hợp.

## Task 6a — Production

[deploy/README.md](deploy/README.md) hướng dẫn chạy image Linux amd64 trên VM, cấu hình Compose, migration, worker, deploy/rollback và backup/restore. `requirements.lock.txt` chỉ cài các dependency runtime cho Docker image. Cách chạy local và file `requirements-dev.lock.txt` tiếp tục dùng như trên.

`/health/version` trả Git SHA được đóng vào image qua build arg `RELEASE_SHA`. Route vận hành này tách khỏi readiness và snapshot OpenAPI. Worker ghi dòng JSON `worker_succeeded` cùng thời gian UTC sau mỗi lần chạy thành công.

## Task 6b — Contract PDF import

Prefix `/api/v1/offerings/{offeringId}/pdf-imports`. Tạo job qua multipart `file`, `kind` và `Idempotency-Key`. Các mutation dùng CSRF. Lấy job để đọc ETag rồi gửi `If-Match` vào retry, lập nhóm hoặc xác nhận. Confirm nhận payload phân theo `kind` và thêm `Idempotency-Key`. Xem OpenAPI về trường đã duyệt và kiểu biên nhận.

Giảng viên phải là chủ job và còn quyền với lớp để đọc nguồn, preview hoặc nhận lại biên nhận. Source và preview hết hạn sau 24 giờ. Worker cleanup xóa bytes và dữ liệu preview hết hạn, giữ khóa/hash và biên nhận chống replay vô thời hạn trên database pilot. Source nằm dưới `ELIO_PRIVATE_FILES_DIR/pdf-imports`; các đường upload học liệu và bài nộp giữ nguyên. Job mới ở `QUEUED` cho đến khi worker riêng nhận job.

### Worker trích xuất PDF

Với API mode local, giữ API đang chạy và mở terminal thứ hai trong checkout backend. Dùng cùng cấu hình DB và thư mục tệp local. Cấu hình bên dưới chỉ dùng provider giả.

```sh
source .venv/bin/activate
ELIO_PDF_PROVIDER=fake python -m app.worker --serve-pdf-imports
```

Job QUEUED được xử lý bởi `python -m app.worker --process-pdf-imports` (một job) hoặc `--serve-pdf-imports` (vòng lặp). Dùng `ELIO_PDF_PROVIDER=fake` với fixture tổng hợp. Giá trị mặc định `off` giữ worker tắt. Để dùng Gemini, đặt `ELIO_PDF_PROVIDER=gemini`, `ELIO_GEMINI_API_KEY` và tùy chọn `ELIO_GEMINI_MODEL` (mặc định `gemini-3.1-flash-lite`). Cấu hình key vào môi trường worker, không chuyển vào API, frontend hay log. Chỉ gửi PDF mẫu tổng hợp qua gói miễn phí.

Worker kiểm tra lease và quyền lớp trước khi dùng AI. Parser `pypdf` đọc theo trang ở tiến trình con với môi trường trống, giới hạn 10 MiB, 30 trang và tối đa 30 giây trong ngân sách 90 giây/lần. PDF mã hóa, hỏng hoặc không có lớp chữ bị từ chối. Gemini nhận JSON gồm số trang và chữ cần trích xuất; output qua Pydantic và đối chiếu đoạn nguồn. Trường thiếu giữ trống và có cảnh báo. Retry tối đa ba lần xử lý. Worker chỉ ghi preview hoặc lỗi. Giảng viên xác nhận qua API để tạo draft.

`--cleanup-staging` dọn cả nguồn và preview PDF đã hết hạn 24 giờ. Xem [cấu hình Compose và vận hành worker](deploy/README.md).
