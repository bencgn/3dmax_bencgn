# Quy ước cửa sổ tool 3ds Max

Theo yêu cầu của người dùng:

- Cửa sổ tool phải nổi trong 3ds Max nhưng không đè lên ứng dụng khác.
- Với PySide, gắn dialog với cửa sổ chính của Max qua `qtmax.GetQMaxMainWindow()`.
- Không bật `WindowStaysOnTopHint` mặc định. Khi bỏ Always on Top, kiểm tra parent để tool không chìm phía sau Max.
- Khi cập nhật cửa sổ đang mở, giữ nguyên thông số và lựa chọn của người dùng.
