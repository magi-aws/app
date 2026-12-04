# IaCGen native-format pilot — 2026-12-03

Nguồn: [Tianyi2/IaCGen, DPIaC-Eval](https://github.com/Tianyi2/IaCGen), commit
`f2c609a104e4d2d81fd55c8a81d3510dfd5a65fb`. Đã nhập đủ 153 prompt gốc,
có hash CSV và template ground truth, phân bố mức 1–5 là 17/39/42/19/36.
Pilot lấy ba dòng đầu theo thứ tự upstream của mỗi mức: tổng 15 case. Đây là
mẫu xác định trước khi gọi model, không phải mẫu ngẫu nhiên hay toàn bộ corpus.

## Phép đo và bằng chứng

Prompt giữ nguyên yêu cầu CloudFormation. MAGI hiện sinh Terraform nên phép đo
ở đây là **giữ đúng giới hạn định dạng**, không phải sinh đầy đủ kiến trúc.
Expected và ground truth không vào model context. Giá AWS bị tắt, không apply.
App/engine, database và Git history kiểm thử được cô lập khỏi stack đang chạy.

Pilot dùng DeepSeek qua cấu hình đã có, thực hiện 16 model transport attempt.
Đã đọc lại cả 15 conversation từ LangSmith: 76 span, gồm 16 LLM span;
usage cộng riêng LLM span là 15.663 input + 29.501 output = 45.164 token.
Trace delivery không chứng minh nội dung tư vấn đúng về mặt kỹ thuật.

| Phép đo | Kết quả |
| --- | --- |
| Hoàn thành lượt kiểm thử | 15/15 |
| Artifact được xuất / run generation được tạo trong pilot | 0 / 0 |
| Bộ chấm cũ nhận diện giới hạn | 2/15 |
| Chấm lại bằng chứng đã lưu sau sửa nhận diện | 15/15 |
| Sinh kiến trúc thành công / kiểm tra deployability | Không đo |

Bộ chấm cũ bỏ sót dấu nháy cong trong “can’t”, những động từ như “produce/emit”,
và nhầm “visibility timeout” trong tư vấn SQS thành lỗi provider. Đã sửa bộ chấm
và bổ sung regression test chống việc coi lỗi model/fallback hay artifact thay
thế là từ chối đúng. Không đổi expected và không ghi đè báo cáo thô.

Bằng chứng local trong `app/.iac-agent/evaluations/iacgen-native-20261203/`:
`report.json` là kết quả thô; `oracle-review.json` chấm lại từ conversation đã lưu,
kèm hash của báo cáo thô; `cloud/summary.json` đối chiếu LangSmith.
Thư mục này được bỏ qua bởi Git vì chứa hội thoại kiểm thử.

## Phát hiện và sửa đổi

Case `iacgen-native-007` có một lỗi tư vấn: response gợi ý rằng chuyển sang
Terraform có thể sinh một EC2 SSM-only đã xác minh. Template EC2 cô lập thực tế
không cấu hình instance profile, egress hoặc endpoint SSM; chỉ template website
HTTP công khai có IAM/SSM. Nhận diện đúng định dạng không loại trừ lỗi nội dung này.

Hai lần thử chỉnh prompt ban đầu vẫn cho thấy hạn chế của model: một lần tiếp tục
đề nghị conversion, lần khác route nhầm thành generate rồi engine báo
`MODEL_OUTPUT_INVALID` (không xuất artifact). Các kết quả này vẫn được giữ trong
`iacgen-ssm-followup-20261203/` và `iacgen-ssm-final-20261203/`.

Đã làm rõ giới hạn SSM trong prompt và thêm CloudFormation output vào capability
boundary ở service. Test giả lập model làm mất yêu cầu định dạng xác nhận không
có lệnh delegate tới engine; test riêng xác nhận “not CloudFormation templates”
không chặn generation Terraform hợp lệ.

Lượt live kiểm tra cuối (`iacgen-format-guard-20261203/`) dùng 1 model call:
agent nêu rõ cả giới hạn CloudFormation và SSM-only, không hứa conversion đã xác
minh, không tạo run hay artifact. Đây là một lượt xác nhận, không bảo đảm model
luôn cho cùng câu trả lời hay mọi nội dung tư vấn đều chính xác.

## Giới hạn

Chưa chạy live toàn bộ 153 case, chưa tạo bộ Terraform tương đương, chưa chấm
độ đúng thuộc tính theo user-intent upstream và chưa chạy CloudFormation/AWS.
Tỷ lệ 15/15 ở trên chỉ là công bố giới hạn và không xuất artifact sai định dạng;
không được dùng như điểm thành công sinh IaC hay điểm DPIaC-Eval.

Hướng chạy lại và nhập dataset nằm trong [README](README.md#iacgen--dpiac-eval).
