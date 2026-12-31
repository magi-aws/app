# MAGI trên PostgreSQL 17

App và engine dùng chung một database, hai schema và hai tài khoản đăng nhập riêng.
Mỗi tiến trình nhận một chuỗi kết nối libpq qua môi trường.

| Tiến trình | Biến | Schema và role runtime | Dữ liệu |
| --- | --- | --- | --- |
| Backend | `IAC_CONVERSATION_DATABASE_URL` | `magi_app` | Hội thoại, lệnh và bộ nhớ tài khoản |
| Engine | `IAC_ENGINE_DATABASE_URL` | `magi_engine` | Run, lệnh, checkpoint, lease, trace, dự án, phiên bản dự án, chi phí và trạng thái triển khai |

Chế độ embedded cần cả hai biến. Khi dùng HTTP, chỉ cấp cho mỗi dịch vụ URL của chính nó.
Không đưa URL vào tham số lệnh, log hoặc frontend. Không chạy với `set -x`.
Các tệp Git trong `IAC_VERSION_DIRECTORY` (mặc định là `code-versions` cạnh đường dẫn
`--db`) vẫn ở trên đĩa. Sao lưu và khôi phục thư mục này cùng thời điểm với database.
Dùng ổ bền vững nếu cần giữ lịch sử khi thay task. Không dùng chung thư mục Git giữa
các bản cài đặt độc lập.

## Máy phát triển

Từ thư mục chứa ba repo, dùng môi trường Python đã cài `app/backend[postgres]` và
`multi-agent-system[postgres]`. Cần Docker Compose, OpenSSL và quyền chạy Docker.

```bash
. ~/magi-dev/env.sh
make -C infra .env.pg-password
docker compose -f infra/docker-compose.yml --profile postgres up -d --wait postgres
"$IAC_TEST_PYTHON" app/scripts/postgres_setup.py
```

Compose dùng volume `postgres-data` và chỉ mở `127.0.0.1:55433`. Nếu cần cổng khác,
export `POSTGRES_PORT` trước khi tạo container, chạy setup và khởi động app.
Mật khẩu được sinh một lần trong các tệp bỏ qua bởi Git, quyền 600, tại
`infra/.env.pg-password`, `infra/.env.magi_app` và `infra/.env.magi_engine`.
Giữ các tệp cùng vòng đời với volume. Với volume cũ cần giữ đúng mật khẩu và
sao lưu trước khi chuyển. Setup tạo schema, chạy migration và cấp quyền, không
đổi mật khẩu role đã tồn tại. Không cấp mật khẩu chủ DB cho app.

Sau khi chuyển dữ liệu hoặc với database mới, chạy
`MAGI_DB=postgres MAGI_MCP=0 MAGI_COST=disabled ./start-app.sh`.
Script cũng nhận hai biến kết nối đã cấp sẵn. Khi tự chạy backend local với
role tối thiểu, đặt `IAC_INITIALIZE_SCHEMA=0`. SQLite vẫn dùng được khi bỏ hai URL
và không chọn PostgreSQL. Stack thử nghiệm độc lập `scripts/docker-stack.py`
tự tạo mật khẩu ở `backend/.env.postgres.json` và chạy dịch vụ `migrate` trước engine.

## Chuyển một bản SQLite kết hợp

Dừng ghi khi chốt bản sao. Dùng SQLite backup hoặc lấy bản sao nhất quán có cả WAL.
Giữ nguyên nguồn và thư mục Git dự phòng. Chạy setup trước, không mở app trên đích
trong lúc chép. Với máy phát triển ở trên, chạy trong subshell để biến của chủ DB hết
hiệu lực sau lệnh. Với RDS, cấp `IAC_MIGRATION_DATABASE_URL` qua secret có TLS và
quyền trên cả hai schema trong tác vụ chuyển dữ liệu riêng.

```bash
(
  export IAC_MIGRATION_DATABASE_URL="postgresql://magi:$(<infra/.env.pg-password)@127.0.0.1:${POSTGRES_PORT:-55433}/magi"
  "$IAC_TEST_PYTHON" app/scripts/import_sqlite.py /path/to/copy/runs.sqlite
  # Kiểm tra số dòng và SHA-256, nhập mã từ dòng Dry run
  read -r digest
  "$IAC_TEST_PYTHON" app/scripts/import_sqlite.py /path/to/copy/runs.sqlite --apply "$digest"
)
```

Lần đầu chỉ đọc. Lần ghi khóa bảng đích, so sánh số dòng và SHA-256 từng bảng theo
khóa ổn định, giữ thứ tự hội thoại và đặt lại sequence. Bảng deployments có thể
vắng khi tắt triển khai. Dữ liệu giống hệt được giữ nguyên. Sai mã, dữ liệu đích
khác hoặc lỗi đối chiếu làm rollback giao dịch. Chỉ chuyển khi thấy `Verified`.
Chạy lại được trước khi ghi dữ liệu mới. Muốn quay lui sau khi đã mở ghi phải
đối soát dữ liệu phát sinh, không tự động đồng bộ ngược về SQLite.

## Staging và production

Dùng RDS for PostgreSQL 17. Cấp hai secret runtime khác nhau, DNS của RDS,
`sslmode=verify-full` và `sslrootcert=/etc/ssl/certs/magi-rds.pem`.
Backend cần `IAC_MANAGED_POSTGRES=1`. Engine tự buộc TLS và kiểm tra phiên bản
khi `IAC_ENVIRONMENT` là `staging` hoặc `production`. Thiếu cấu hình thì dừng.
Không dùng tài khoản master. Tạo trước hai schema và đặt search_path của mỗi
role chỉ tới schema tương ứng. Với từng chủ schema riêng, cấp tạm
`IAC_MIGRATION_DATABASE_URL` trỏ đúng schema, chạy lần lượt
`python -m iac_studio.migrate` và `python -m iac_agent.migrate` trong image tương ứng.
Migration engine ghi từng phiên bản vào `engine_schema` trong cùng giao dịch.

Chỉ cấp CONNECT database, USAGE schema tương ứng và các quyền sau cho runtime.
Các lệnh chạy sau migration, với hai role đăng nhập đã được tạo riêng.

```sql
ALTER ROLE magi_app IN DATABASE magi SET search_path TO magi_app;
ALTER ROLE magi_engine IN DATABASE magi SET search_path TO magi_engine;
GRANT USAGE ON SCHEMA magi_app TO magi_app;
GRANT USAGE ON SCHEMA magi_engine TO magi_engine;
GRANT SELECT, INSERT, UPDATE ON magi_app.assistant_conversations,
  magi_app.assistant_commands, magi_app.user_memory TO magi_app;
GRANT SELECT ON magi_engine.engine_schema TO magi_engine;
GRANT SELECT, INSERT ON magi_engine.idempotency, magi_engine.project_commands,
  magi_engine.project_revisions, magi_engine.monthly_cost_estimates TO magi_engine;
GRANT SELECT, INSERT, UPDATE ON magi_engine.runs, magi_engine.run_trace_links,
  magi_engine.run_execution, magi_engine.projects, magi_engine.deployments TO magi_engine;
```

Không cấp CREATE, quyền chủ bảng hoặc quyền trên schema kia. Mỗi engine dùng
tối đa 8 kết nối, chờ pool 3 giây. Lỗi giữa giao dịch trả lỗi tạm thời, không
tự gửi lại lệnh có kết quả commit chưa rõ. Khi gửi lại, giữ khóa idempotency.
Định kỳ thử `pg_dump -Fc` và `pg_restore --exit-on-error --no-owner --no-acl`
trên server rỗng. Dùng biến libpq hoặc tệp mật khẩu quyền 600. Cấp lại role,
search_path và quyền sau khi khôi phục, đối chiếu dữ liệu và phục hồi Git riêng.
