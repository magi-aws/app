# MAGI AWS — xem cấu hình và mã IaC ngay trên sơ đồ

[Mở bản mẫu](inspector-preview.html) từ checkout bằng trình duyệt. Chọn **EC2 → Mã IaC → Cả tệp**, bấm dòng 62 để chuyển sang S3. Chọn khối versioning ở dòng 83 rồi quay lại **Cấu hình**. Bản mẫu chạy cục bộ với một tệp Terraform cố định từ [ca kiểm thử private-ec2-s3](../frontend/tests/fixtures/architecture-cases.json). Bản mẫu chưa nối API, chưa hỗ trợ chỉnh sửa hoặc triển khai.

## Những điểm đáng học từ demo Brainboard

Đã xem ba đoạn minh họa công khai trên [trang chủ Brainboard](https://www.brainboard.co/). Đây là video giới thiệu, chưa kiểm tra ứng dụng sau đăng nhập. Mở các liên kết bên dưới để đối chiếu từng thao tác.

| Đoạn demo | Quan sát | Quyết định cho MAGI |
| --- | --- | --- |
| [Self-service](https://s3.amazonaws.com/webflow-prod-assets/65804fa74751b18ff1417299/65aefd1fef7c94e12eda7260_self-serve%20%281%29.mp4) · 0–2 giây | Chọn Key Vault, sơ đồ làm nổi bật node, thanh thao tác xuất hiện gần node, trình soạn thảo đánh dấu khối tương ứng. | Một lần bấm mở panel tại chỗ. Nút ngữ cảnh ưu tiên xem nguồn, hỏi MAGI và thêm vào chat. Giữ nguyên mức zoom. |
| Cùng clip · 4–9 giây | Form bên cạnh chia tham số bắt buộc và nâng cao, đưa ra gợi ý tham chiếu. Mã vẫn hiện bên phải. | Desktop giữ canvas ở giữa. Panel phải có hai chế độ do người dùng chọn. Tách giá trị khai báo, biểu thức và phần còn thiếu. Đưa liên kết về tài nguyên được tham chiếu. |
| [Templates](https://s3.amazonaws.com/webflow-prod-assets/65804fa74751b18ff1417299/65a9ac92d592c6e7dc528f81_templates-motion%20%281%29.mp4) · 0–8 giây | Bố cục ba vùng, tìm mẫu bằng hình thu nhỏ, mở phần giải thích các lớp kiến trúc và biến đầu vào. | Đổi vùng trái thành cây tài nguyên và tìm kiếm trong run. Trang trống gợi ý vài yêu cầu mẫu có hình minh họa, bấm chỉ điền vào chat để sửa. Người dùng vẫn bắt đầu được từ mô tả tự do. |
| [CI/CD](https://s3.amazonaws.com/webflow-prod-assets/65804fa74751b18ff1417299/65a99e3b346b2bb9bb5c4bbe_cicd-motion%20%281%29.mp4) · 0–9 giây | Các bước kiểm tra, review và chạy có trạng thái riêng. Chọn bước để xem chi tiết rồi xem log phía dưới. | Sau beta, cho chọn bước trong Checklist để thấy bằng chứng, lỗi và tài nguyên bị ảnh hưởng. Hiển thị rõ bước chưa chạy. Tránh đưa log thô chứa dữ liệu khách hàng ra UI. |

[Tài liệu về cloud resource](https://docs.brainboard.co/cloud-architectures/cloud-resource) mô tả liên kết hai chiều giữa node và mã. [Resource Configuration](https://docs.brainboard.co/cloud-design/right-panel/resource-configuration) còn có form, code và state. Brainboard hỗ trợ cả tài nguyên riêng lẻ và module. Điểm MAGI nên tập trung là truy nguyên từ yêu cầu đã xác nhận qua thiết kế, kiểm tra và mã sinh ra. Một người dùng có thể hỏi vì sao EC2 không có IP công khai ngay từ dòng cấu hình đó.

## Phạm vi bản đầu

- **Khung làm việc.** Tái dùng tiêu đề dự án, tìm kiếm và điều khiển của console. Khi chưa có run thì hiển thị chat. Khi có kết quả, mở sơ đồ đã sinh cùng danh sách tài nguyên có thể thu gọn. Giữ draw.io để tránh triển khai hai bộ render trước beta. Dùng màu xanh MAGI, icon AWS hiện có, nền chấm nhẹ và một màu chọn nhất quán cho danh sách, node và nguồn.
- **Chọn tài nguyên.** Click hoặc Enter trên danh sách chọn theo địa chỉ Terraform. Nhấn Escape đóng panel và trả focus về nơi chọn. Nhấn vào liên kết bên trong panel chuyển node, kể cả tài nguyên cấu hình đang ẩn. Giữ chế độ trong tùy chọn giao diện, không lưu mã hay ID tài nguyên vào tùy chọn chung. Trên điện thoại, dùng panel dưới sơ đồ có thể mở rộng và thu gọn.
- **Cấu hình.** Hiển thị tên, địa chỉ, vùng, thuộc tính quan trọng, liên kết và nguồn. Giữ nguyên `var.ami_id` khi chưa có giá trị. Phân biệt “Tắt”, “Chưa khai báo” và “Chưa kiểm tra”. Chỉ hiển thị lý do khi có bằng chứng từ lượt chat hoặc quy tắc đã áp dụng. Ask MAGI truyền đúng context resource hiện có.
- **Mã IaC.** Chỉ đọc, nút sao chép khối, tệp và số dòng, chuyển giữa một khối và cả tệp. Bấm dòng khai báo trong cả tệp chọn ngược node. S3 có các khối phụ cho public access, mã hóa và versioning. Mỗi khối có liên kết riêng và quay về cùng bucket. Phân biệt quan hệ Terraform với lưu lượng mạng thực tế.
- **Khi đổi phiên bản.** Xóa lựa chọn và dữ liệu cũ, hủy fetch, bỏ kết quả về muộn. Không lấy graph hiện tại để diễn giải mã cũ khác hash. Nếu bản lịch sử chỉ có mã, mở tệp chính xác và giải thích thiếu sơ đồ tương ứng.
- **Sau beta.** Thử yêu cầu thay đổi bằng hội thoại gắn resource, hiển thị diff, chạy lại validation và chỉ lưu thành revision mới khi người dùng xác nhận. Hoãn đồng bộ chỉnh sửa hai chiều bằng kéo thả và HCL tự do đến khi giữ được biểu thức, comment, module và nguồn gốc thay đổi.

## Hợp đồng giữa backend và frontend

Mở rộng `GET /api/v1/runs/{run_id}/resources/{address}` trong [resources.py](../backend/iac_studio/resources.py). Giữ `configuration`, `bucket_settings` và `related`. Thêm danh sách `source_blocks` sau kiểm tra owner, trạng thái công bố, địa chỉ thuộc graph và hash tệp theo manifest. Ví dụ metadata của khối chính trong tệp mẫu bên trên được biểu diễn như sau.

```json
{
  "source_blocks": [{
    "address": "aws_instance.app",
    "role": "primary",
    "path": "main.tf",
    "sha256": "4f2e807ee4feae9146b4db4b1db2a680fbdcc3ded0c534dac3c0ecd3feb08d93",
    "start_line": 48,
    "end_line": 60
  }]
}
```

1. Sinh chỉ mục cho cả run tại lúc publish hoặc khi đọc lần đầu, khóa theo owner, run và hash. Lấy vị trí bắt đầu/kết thúc chính xác từ parser HCL, thêm offset byte cho block cùng dòng. Trả lát cắt nguồn thật từ artifact bất biến. Các số dòng trong bản mẫu chỉ đúng với fixture đó. Không dò ngoặc bằng regex, không dựng lại HCL từ JSON và không gọi LLM khi bấm node.
2. Với `main.tf.json`, dùng đường dẫn JSON Pointer và nhãn Terraform JSON. Nếu chỉ có object đã định dạng lại, nói rõ đó là bản hiển thị. Nếu không xác định được khối, giữ phần cấu hình và mở tệp nguồn cùng phiên bản. Nếu hash sai, chặn hiển thị nguồn và báo lỗi. Icon Internet và đường minh họa không có mã thì không tạo liên kết giả.
3. Theo dõi liên kết phụ bằng tham chiếu đã phân tích hoặc evidence của graph. Phân biệt `primary` và `related`. Truy vấn cả tệp lấy chỉ mục địa chỉ → node qua cùng biên kiểm tra quyền. Giới hạn bản đầu theo các tệp và địa chỉ phẳng mà API hiện hỗ trợ. Module lồng, count và for_each chưa xác định được phải có trạng thái rõ ràng.
4. Đưa lựa chọn chung lên [Results](../frontend/src/features/outputs/Results.tsx), kết nối [ArchitectureCanvas](../frontend/src/features/outputs/Architecture.tsx) và [ResourceInspector](../frontend/src/features/outputs/ResourceInspector.tsx). Giữ kiểm tra origin và source của iframe. Mở rộng kiểu ResourceDetails và bản dịch VI/EN. Kết xuất code dạng text. Kiểm tra quyền xem và sao chép theo cùng quy tắc với tải artifact.

## Kiểm thử nghiệm thu

| Ca | Kỳ vọng |
| --- | --- |
| S3 ở Tokyo | UI bật versioning. Khối versioning trỏ đúng bucket và byte nguồn trùng artifact tải về. |
| Hai subnet ở Frankfurt | Chọn subnet thứ hai hiện đúng CIDR 10.20.2.0/24, cả khi hai request về ngược thứ tự. |
| EC2 ở Singapore | Chọn mã security group chuyển đúng node. Ask MAGI gửi địa chỉ đó. Không tự suy ra đường ra Internet. |
| HCL có chuỗi chứa ngoặc, nested block, heredoc và comment | Sao chép đúng khối, giữ nguyên định dạng. Cấu hình thiếu trường vẫn đọc được phần khác. |
| Đổi run, logout, account khác, hash sai | Không lóe mã cũ. Chặn truy cập chéo cả nguồn và version. |
| Mobile và bàn phím | Chuyển Cấu hình ↔ Mã IaC, đóng/mở và chọn lại không mất focus hoặc zoom. Dark mode và VI/EN không làm thay đổi nội dung nguồn. |

Theo dõi tiến độ hạ tầng và tiêu chí mở beta trong [kế hoạch phát hành](../../infra/RELEASE-PLAN.md).
