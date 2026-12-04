# LangSmith intake / generation review — 2026-12-03

Đã đọc response và cây trace thực tế từ project LangSmith, không chỉ dựa vào
assertion local. Phạm vi chính là bản thử intake LangGraph với app model
DeepSeek đã lưu, database cô lập và engine fixture làm đối chứng.

## Routing

Lần kiểm tra tổng hợp cuối: 5/5 hội thoại, 10 lượt, 11 model transport attempt.
Cloud readback xác nhận đủ 10 lượt và 102 span cùng liên kết cha–con cho phần
assistant. Expected và bản yêu cầu ground truth không được đưa cho model.

| Case | Đường đi quan sát được | Engine |
| --- | --- | --- |
| Landing page toàn file tĩnh, sau đó Vite/React | CAPABILITY_GAP, tiếp tục tư vấn | Không tạo run EC2 |
| S3 backup chưa chọn region | NEEDS_INPUT → trả lời Tokyo → READY → handoff | Một run S3 thành công |
| Website chưa chọn static hay server | NEEDS_INPUT → xác nhận static → CAPABILITY_GAP | Không tạo run |
| Đổi Node.js server sang static | NEEDS_INPUT → spec revision tăng → CAPABILITY_GAP | Không tạo run |
| EventBridge + SQS FIFO + DLQ | Model đề xuất generate → service nhận capability gap → design | Không giao việc thiếu thành phần |

Các node `intake.interpret`, `intake.update_spec`, `intake.select_action` và
`intake.assess` xuất hiện trong đủ 10 lượt. Quan sát được 3 `intake.clarify`,
1 `intake.handoff`, 5 `intake.respond`, 1 `intake.design` và đúng một
`tool.engine.generate`. Không thấy chuỗi gọi tool lặp vô hạn trong mẫu này.

Lần đầu có lỗi coi lựa chọn static chưa được chốt là yêu cầu bắt buộc. Một lượt
kiểm tra sau đó còn ưu tiên câu hỏi domain thay vì báo template static chưa có.
Đã sửa hai trường hợp và giữ nguyên các báo cáo thất bại để đối chiếu; không
đổi expected theo response. Các test cố định cũng kiểm tra restart, giữ facts,
phiên bản yêu cầu, region tự suy đoán và không thay kiến trúc bằng mẫu nhỏ hơn.

## Hiệu suất

- Thời gian mỗi lượt: trung bình **8,75 s**, median **7,97 s**, min **4,51 s**,
  max **17,15 s** trong lượt kiểm tra tổng hợp cuối.
- Tổng thời gian lượt: 87.498 ms; tổng thời gian gọi model: 84.726 ms, khoảng 97%.
  Phần chênh lệch gồm điều phối, lưu trữ và engine; không được coi toàn bộ là
  overhead riêng của LangGraph.
- 25.595 input + 15.891 completion = **41.486 token**, cộng từ 11 LLM span,
  không cộng rollup ở span cha. Đây là usage provider báo cáo, không phải hóa đơn.
- Có một lỗi `MODEL_OUTPUT_INVALID`; lần gọi sửa tiếp theo thành công.

Nhận định: cổng bàn giao đã hữu ích trên các case này, nhưng độ trễ và token
chưa tối ưu. Nên đo tiếp phần context bị lặp, kích thước schema/response và lỗi
provider trước khi thêm nhiều lượt model. Không có bằng chứng rằng thêm vai
agent sẽ tự giảm độ trễ.

## Generation và lỗi liên kết trace

Trong lần tổng hợp, generation dùng fixture và kiểm tra catalog/HCL. Không có
Terraform init/validate/plan/apply hoặc kiểm chứng deployability AWS. Một run S3
thành công chỉ là đối chứng cho việc handoff đúng lúc.

Cloud audit phát hiện các `engine.run` của adapter embedded nằm ở root riêng,
`thread_id=null`. Đã thêm cầu nối trace context tại `EmbeddedEngine.create_run`
và `answer_run`, cùng regression test kiểm tra trace/session/parents. Luồng HTTP
giữ nguyên cơ chế propagation sẵn có.

Lượt live kiểm tra riêng sau sửa: 1/1 hội thoại S3, 2 lượt, 3 model attempt.
Đã đọc lại 29 span trên cùng conversation: có `engine.embedded.request`,
`engine.run`, `workflow.plan`, `workflow.review`, `workflow.publish` cùng cây
assistant. Đây vẫn là engine fixture, không phải bằng chứng chất lượng engine
dùng model thật hoặc MCP đang chạy trong container.

Model còn có thể đưa chi tiết chưa được chứng minh trong phần đề xuất. Ví dụ,
response nội bộ của case S3 đề cập TLS-only policy và versioning trong khi artifact
đối chứng không có hai resource tương ứng. Ở lượt này service chỉ hiển thị câu
hỏi region và kết quả từ engine, không hiển thị các lời hứa đó. Vì vậy không nên
coi nội dung model hoặc trạng thái trace success là bằng chứng artifact đáp ứng
mọi yêu cầu. Các câu trả lời tư vấn vẫn cần được đánh giá về nội dung riêng.

## Bằng chứng và trạng thái runtime

Trong `app/.iac-agent/evaluations/`:

- `intake-graph-20261203/`: lần đầu 4/5.
- `intake-graph-release-20261203/`: lỗi ưu tiên câu hỏi thiết kế còn lại.
- `intake-graph-verified-20261203/`: lần tổng hợp 5/5, report và cloud readback.
- `intake-trace-linked-20261203/`: xác nhận cây trace embedded sau sửa.

Các thư mục này chứa transcript kiểm thử nên không đưa vào Git. Tài liệu cơ chế
và lệnh chạy lại ở [assistant-orchestration.md](../docs/assistant-orchestration.md).

Docker daemon/socket `/mnt/wsl/docker-shared/docker.sock` không có trong lúc cập
nhật nên chưa triển khai bản này vào stack `18088`. Có source preview riêng ở
`http://localhost:18089/intake-demo`, dùng app model thật, engine fixture và dữ liệu
kiểm thử cô lập. Native LangGraph checkpointer/interrupt chưa được triển khai;
trạng thái giữa các lượt lưu trong conversation repository.
