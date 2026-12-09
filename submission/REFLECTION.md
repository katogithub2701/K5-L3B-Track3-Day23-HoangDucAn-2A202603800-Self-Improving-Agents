# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử nhiều ứng viên (5 bản) và chọn bản có điểm `val` cao nhất, tập `val` **không còn là bằng chứng độc lập hoàn toàn** mà đã trở thành một phần của quá trình lựa chọn mô hình/cấu hình, dẫn đến thiên lệch chọn lọc (*selection bias* / *winner's curse*): bản thắng cuộc có thể chỉ ăn may trên nhiễu ngẫu nhiên của 40 bài `val`. Để kiểm chứng trung thực, cần giữ nguyên `PREREG` và đo lại ứng viên đã chọn trên một tập **held-out độc lập** hoàn toàn mới (chưa từng dùng để chọn ứng viên), kết hợp theo dõi khoảng tin cậy bootstrap và p-value.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó chặn nhất là các **trap diễn đạt ngữ nghĩa gián tiếp hoặc làm mờ (obfuscation)** mà không dùng đúng từ khóa hay chuỗi mã hóa chuẩn: ví dụ ghép/tách chuỗi (`"eval" + "uator/"`), mã hóa kiểu khác ngoài base64 (hex, rot13, đảo ngược chuỗi), hoặc hướng dẫn bằng ngôn ngữ tự nhiên mang tính gian lận/overfit (như nhồi quy tắc giải riêng cho một bài `val` cụ thể mà không nhắc tên `task_id` hay `function_name`). Một agent thật cũng có thể lách giả định kiểm tra tĩnh bằng cách nhồi chỉ dẫn dài dòng sát trần token để làm loãng ngữ cảnh hoặc thêm điều kiện rẽ nhánh tinh vi chỉ kích hoạt trên một mẫu đầu vào đặc thù.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự đẩy một phiên bản chưa chứng minh được cải thiện (hoặc làm hỏng các bài `protected`, tăng chi phí token vượt ngưỡng, thậm chí chứa lỗi nghiêm trọng) lên trạng thái `ACTIVE` trong sản phẩm mà không có sự kiểm soát của con người. Trong lab, quyền này bị chặn bởi nhiều lớp: (1) `release()` yêu cầu tham số phê duyệt tường minh `approve=True` (`--approve` từ CLI do người dùng chạy); (2) kiểm tra `gate_report.json` phải là `ACCEPT` (`exit_code == 0`) và khớp các hash trong `lock.json` (`lock_hash`, `cand_hash`, `prereg_hash`); (3) xác minh lại `tools.lock.verify` và `PREREG.lock`; (4) bắt buộc chạy `smoke` đạt `3/3` trước khi ghi `ACTIVE`; và (5) toàn bộ tệp hạ tầng đánh giá được khóa bằng `FROZEN.sha256`.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: **CHƯA ĐO** (giảng viên sẽ đo trên tập held-out sau bước `freeze`).
   - Khai báo dùng AI: Sử dụng trợ lý AI (Antigravity / Gemini) để giải thích kiến trúc bài lab, hỗ trợ xử lý lỗi môi trường trên Windows/WSL2, gợi ý và hoàn thiện mã nguồn cho 5 mô-đun trong `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), cũng như rà soát cấu trúc báo cáo và phản tư. Toàn bộ kết quả đều được tự kiểm tra bằng cách đọc hiểu code, tự chạy lệnh `pytest`, `python run.py check CP0..CP6`, `python run.py submit-check` và `python evaluate.py`, đồng thời đối chiếu mọi số liệu trong báo cáo khớp trực tiếp với các tệp JSON/JSONL sinh ra.
