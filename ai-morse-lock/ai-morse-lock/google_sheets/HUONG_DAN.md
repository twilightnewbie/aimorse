# Dashboard Node-RED + lưu Google Sheets – AI Morse Lock (N01)

```
ESP32 ──MQTT──► Node-RED (dashboard) ──HTTP──► Google Apps Script ──► Google Sheet + Google Drive (ảnh)
morse_ai.py (ảnh người lạ) ──MQTT──┘
```

## 1. Tạo Google Sheet + Apps Script (~5 phút)
1. Mở **https://sheets.new** → đặt tên `AI Morse Lock - Nhat ky`.
2. **Tiện ích mở rộng → Apps Script** → xóa code mẫu → dán toàn bộ `Code.gs` → **Lưu**.
3. Chọn hàm **`caiDat`** ở thanh trên → **▶ Chạy** → *Xem lại quyền* → chọn tài khoản → **Nâng cao → Đi tới … (không an toàn)** → **Cho phép**.
   Sheet sẽ có 4 tab: `SuKien`, `TrangThai`, `AnhChup`, `ThongKe`.
4. **Triển khai → Tùy chọn triển khai mới** → bánh răng → **Ứng dụng web**
   - Thực thi với tư cách: **Tôi**
   - Người có quyền truy cập: **Bất kỳ ai**
   → **Triển khai** → copy **URL ứng dụng web** (đuôi `/exec`).
5. Dán URL vào trình duyệt → thấy `{"ok":true,"msg":"AI Morse Lock logger dang chay"}` là xong.

> Sửa `Code.gs` về sau: **Triển khai → Quản lý tùy chọn triển khai → ✏ → Phiên bản: Mới → Triển khai** (URL giữ nguyên).

## 2. Node-RED
1. Cần Node.js LTS. Cài và chạy:
   ```
   npm install -g --unsafe-perm node-red
   node-red
   ```
   Mở **http://127.0.0.1:1880**
2. ☰ → **Manage palette → Install** → tìm `node-red-dashboard` → **Install**.
3. ☰ → **Import** → chọn `nodered/flows.json` → **Import**. (Đã import bản cũ thì xóa tab cũ trước.)
4. Double-click node **⚙ CẤU HÌNH (sửa ở đây)**:
   - `SHEET_URL`: dán URL `/exec` ở bước 1.4
   - `SHEET_LINK`: link Google Sheet (để có nút "Mở Google Sheet" trên dashboard)
   → **Done → Deploy**.
5. Dashboard: **http://127.0.0.1:1880/ui**

## 3. Dữ liệu lưu ở đâu
| Dữ liệu | Nơi lưu |
|---|---|
| Sự kiện: mở khóa, sai mã, khóa tạm, cạy cửa, có người… | Google Sheet → tab **SuKien** |
| Trạng thái hiện tại (khóa, cửa, người, Wi-Fi…) | tab **TrangThai** (1 dòng, cập nhật khi có thay đổi, tối đa 1 lần/phút) |
| Thống kê theo loại sự kiện (tổng + hôm nay) | tab **ThongKe** (tự tính bằng công thức) |
| Ảnh người lạ / nhập sai / cạy cửa | Google Drive → thư mục **AI Morse Lock - Anh chup**, link ở tab **AnhChup**; bản gốc trên laptop: `ai/captures/` |
| Bản sao sự kiện offline | `morselock_events.csv` trong thư mục đang đứng khi gõ lệnh `node-red` |
| Mã mở khóa | Chỉ trong bộ nhớ NVS của ESP32, không gửi lên mạng |

- Mất mạng: Node-RED giữ hàng đợi, **tự gửi lại mỗi 60s** (tối đa 5 lần/bản ghi).
- Khởi động lại Node-RED: dashboard **tự nạp 30 sự kiện gần nhất** + thống kê hôm nay từ Sheet.

## 4. Lỗi thường gặp
| Dashboard báo | Sửa |
|---|---|
| `Chưa cấu hình` | Chưa dán `SHEET_URL` trong node ⚙ CẤU HÌNH, hoặc chưa Deploy |
| `Phản hồi lạ – kiểm tra Web App…` | Triển khai lại Web App với quyền **Bất kỳ ai** |
| `Apps Script: sai token` | `TOKEN` trong Code.gs ≠ `SHEET_TOKEN` trong Node-RED |
| Ảnh không lên Drive | Chạy lại hàm `caiDat` để cấp quyền Google Drive |
| ESP32 `offline` | Hơn 25s không nhận trạng thái từ ESP32 → kiểm tra Serial `[MQTT] OK` |
| Ô ảnh trống | `morse_ai.py` chưa chạy (ảnh do AI gửi khi sai mã / cạy cửa / người lạ, hoặc nút "Chụp ảnh AI") |
