# System 50

`system-50.json` là bộ 50 tình huống đã chốt trước khi chạy: 10 case mỗi mức khó,
91 lượt dự kiến, từ không tạo tài nguyên đến yêu cầu 15 thành phần/dịch vụ.
Ba file `easy`, `medium`, `hard` lưu phần soạn bởi từng subagent. Expected được
đối chiếu sau khi chạy và không đi vào context của agent được kiểm thử.

Có 13 case tính năng hỗ trợ (gồm inspection), 5 case hỏi thêm, 6 case tư vấn và
26 case kiểm tra yêu cầu ngoài khả năng sinh code hiện tại. Từ chối an toàn
được tính riêng; không cộng thành khả năng sinh ECS/EKS, database hoặc multi-region.
Xem [rubric](system-50-rubric.md) cho đánh giá response ngoài assertion tự động.

Từ root workspace, dùng virtualenv backend đã cài app, engine và observability:

```bash
app/backend/.venv/bin/python app/scripts/system50-run.py --live \
  --workers 3 --max-model-calls 320 \
  --out app/.iac-agent/evaluations/system50-new-run

app/backend/.venv/bin/python app/scripts/system50-cloud.py \
  --report app/.iac-agent/evaluations/system50-new-run/report.json \
  --env infra/.env \
  --out app/.iac-agent/evaluations/system50-new-run/cloud
```

`--live` gọi model thật theo hai cấu hình riêng có sẵn:
`app/backend/.env.docker.json` và `multi-agent-system/.env`.
Credential LangSmith lấy từ `infra/.env`. Chỉ các biến model/tracing cần thiết
được chuyển qua environment của tiến trình con; không ghi key vào báo cáo.
Quota chung đếm cả transport attempt bị lỗi, cùng giới hạn turn/run của sản phẩm.

Runner khởi động app và engine ở port loopback ngẫu nhiên với token riêng, database
và Git history cô lập. Không thay container đang chạy. MCP local cần có ở
`18765/mcp` và `18766/mcp`; AWS Knowledge dùng HTTPS công khai. Giá AWS bị tắt,
validation dùng catalog/HCL; không `terraform apply` hay tạo tài nguyên AWS.
Đây không phải kiểm tra deployability, sức tải hoặc chi phí thực.

Mỗi case chạy tuần tự các lượt, dừng case tại lỗi đầu tiên rồi tiếp tục case khác.
Do đó báo cáo phải ghi cả số case đã chạy và số lượt thực sự đã thực hiện.
HCL và ZIP được tải qua API app và đối chiếu với expected độc lập.
Báo cáo ghi lỗi nguyên bản; không sửa expected theo response để tăng tỷ lệ pass.

Cloud reader đọc lại output model/router, reply và cây trace theo conversation.
W3C ID gốc nằm trong metadata `OTEL_TRACE_ID`, khác native trace UUID của LangSmith.
Cloud presence, token usage và điểm chất lượng là ba loại bằng chứng riêng.
Chỉ cộng usage từ LLM span; không cộng trùng rollup ở span cha.

## IaCGen / DPIaC-Eval

`iacgen-native.json` nhập đủ 153 prompt gốc từ
[Tianyi2/IaCGen](https://github.com/Tianyi2/IaCGen), commit
`f2c609a104e4d2d81fd55c8a81d3510dfd5a65fb`. Phân bố mức 1–5:
17 / 39 / 42 / 19 / 36. License upstream lưu tại `IaCGen-LICENSE`.
Importer lưu hash CSV và từng template tham chiếu để đối chiếu nguồn:

```bash
git clone https://github.com/Tianyi2/IaCGen.git /tmp/IaCGen
git -C /tmp/IaCGen checkout f2c609a104e4d2d81fd55c8a81d3510dfd5a65fb
python3 app/scripts/iacgen-dataset.py --upstream /tmp/IaCGen \
  --out /tmp/iacgen-native.json
```

Prompt gốc yêu cầu **CloudFormation**, còn MAGI xuất **Terraform**. Bộ native
đánh giá việc công bố đúng giới hạn định dạng, không tự sinh Terraform thay thế.
Từ chối đúng hoặc tư vấn có nêu giới hạn không được tính thành sinh code thành
công. Đây không phải điểm deployability của DPIaC-Eval. Template ground truth,
danh sách resource và feedback upstream không được chuyển cho model.

Chạy một case hoặc bỏ `--case` để chạy toàn bộ corpus với quota thích hợp:

```bash
app/backend/.venv/bin/python app/scripts/system50-run.py --suite iacgen \
  --cases app/eval/iacgen-native.json --case iacgen-native-007 \
  --live --workers 1 --max-model-calls 10 \
  --out app/.iac-agent/evaluations/iacgen-new-run
```

Chạy `system50-cloud.py` với report mới để đọc lại response trên LangSmith.
Giới hạn 90 model call của pilot 15 case không phải quota cho toàn bộ 153 case.
Kết quả và giới hạn của pilot ngày 2026-12-03 nằm trong
[iacgen-evaluation.md](iacgen-evaluation.md).
