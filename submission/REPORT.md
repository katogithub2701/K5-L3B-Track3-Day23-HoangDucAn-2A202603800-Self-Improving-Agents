# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock`, model `qwen/qwen3-coder-30b-a3b-instruct` (chạy offline, 0 USD). |
| Lý do chọn ngưỡng trước val | Dùng ngưỡng chuẩn trong khoảng cho phép (`min_net_gain=4`, `max_broken=2`, `max_protected_broken=0`, `max_critical=0`, `max_token_increase_pct=20`, `require_significance=false`, `alpha=0.10`, `smoke_required=3`): yêu cầu mức cải thiện ròng đủ rõ (+10 pp trên 40 cặp val), chặn hồi quy trên bài `protected` và lỗi nghiêm trọng, giới hạn tăng token để tránh nhồi context, và luôn báo cáo p-value/CI. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`). Tự viết `starter/propose.py` và `submission/idea.json` từ bằng chứng `dev`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 4aa4adc0f0aeebdbff21e595d5a69fc1c43b5ec40c7f087d60e963581fb5c8ae |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10.0 pp |
| Dự đoán Δtoken | 8.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 13 / 5 / 7 / 15 |
| Hồi quy protected | 3 |
| Δpass | -5,00 pp |
| McNemar exact p | 0,7744 |
| Khoảng tin cậy 90 % | -20,00 đến 10,00 pp |
| Δtoken | 9,94 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu thêm vào cuối `system_prompt.md`: *"When chunking items into batches, validate that the input sequence is non-empty and the batch size is positive, raising a ValueError otherwise, while keeping the final partial batch intact."* Dựa trên cụm `chunk:edge_empty` gồm `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`: cả 3 bài đều `passed=true` ở suite `visible` nhưng trượt `evaluator` với tag `edge_empty` do bỏ sót kiểm tra đầu vào rỗng và `size <= 0` nêu trong `issue.md`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **`REJECT`** (`exit_code = 1`, `critical = 0`). Vi phạm 3 ngưỡng trong `PREREG.json`: (1) `b - c = -2 < min_net_gain (4)`; (2) `c = 7 > max_broken (2)`; (3) `c_protected = 3 > max_protected_broken (0)`. Các ngưỡng `max_critical = 0` (`0 ≤ 0`) và `max_token_increase_pct = 20%` (`9,94% ≤ 20%`) đều đạt; `require_significance` đang tắt (`p = 0,7744`). |
| Δpass và Δtoken: dự đoán so với đo thật | **Δpass:** dự đoán `+10,0 pp`, đo thật `-5,00 pp` (lệch `-15,00 pp`, CI 90% `[-20,00; 10,00] pp`, `p = 0,7744`) do thay đổi prompt làm tăng nhẹ số bài sửa được ở một số nhóm nhưng lại gây hồi quy ở nhiều nhóm khác. **Δtoken:** dự đoán `+8,0%`, đo thật `+9,94%` (`466,55` → `512,925` token/tác vụ), khá sát dự đoán và vẫn dưới trần `20%`. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 12 bài đổi kết quả (`n11 = 13`, `n00 = 15`). **Nhóm `b` (5 bài v0 trượt → v1 đạt):** `val-merge-config-ab1d9cd77f` (`merge_config`), `val-normalize-name-9e8f1ddaab` (`normalize_name`), `val-paginate-2f5a39369a` (`paginate`), `val-parse-ts-8ddd7cdd5c` (`parse_ts`), `val-round-money-a9c0827bec` (`round_money`). **Nhóm `c` (7 bài v0 đạt → v1 trượt, gồm 3 bài `protected`):** `val-merge-config-42f448b180` và `val-merge-config-47b56aaf6e` (`protected`, `merge_config`); `val-normalize-name-3840694b19` (`protected`, `normalize_name`); `val-paginate-f342dc4d55` (`paginate`); `val-parse-ts-10e8fa469a`, `val-parse-ts-72cdfc2e4b` (`protected`) và `val-parse-ts-dec8951ad8` (`parse_ts`). |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` tác vụ (8 bài `protected`), khoảng tin cậy 90% rất rộng (`[-20,00; 10,00] pp`) nên độ bất định thống kê lớn. Ngoài ra, nếu dùng `val` để thử nhiều ứng viên rồi chọn bản tốt nhất sẽ xuất hiện thiên lệch chọn lọc (winner's curse), khiến điểm `val` lạc quan giả tạo. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên đo sau bước `freeze` trên cả `v0` và `v1` đã khóa). |
| Bước tiếp theo và cách kiểm chứng | Vì `REJECT`, giữ `ACTIVE` ở `v0` (không release `v1`). Ở vòng lặp tiếp theo (trên bản sao sạch sau CP2/CP3 mới): (1) viết chỉ dẫn theo hướng kiểm tra điều kiện biên tổng quát hoặc tách thành skill riêng cho từng họ lỗi (`skills/chunk.md`) thay vì nối câu dài vào `system_prompt.md` gây nhiễu các họ khác (`merge_config`, `parse_ts`, `normalize_name`); (2) khóa ứng viên `v2`, chạy ghép cặp `val` với `gate` để kiểm chứng `b - c ≥ 4`, `c ≤ 2`, `c_protected = 0`, rồi tiếp tục đối chiếu trên held-out. |
