# AI Morse Smart Lock – Khóa cửa mở bằng cử chỉ tay mã Morse

Đồ án môn **Internet of Things (IT4735)** – Đề tài 09, nhóm **N01**, Trường Đại học Công Thương TP.HCM (HUIT).
GVHD: ThS. Võ Hoàng Hải. Thành viên: Tô Duy Tài (nhóm trưởng, AI & Vision), Phạm Gia Khánh (IoT & vi điều khiển).

Người dùng đứng trước cửa, làm chuỗi cử chỉ tay trước camera. Mỗi cử chỉ là một ký hiệu Morse (chấm, gạch, hết chữ, gửi mã).
Laptop nhận diện cử chỉ bằng MediaPipe rồi gửi ký hiệu qua MQTT. ESP32 giải mã Morse, so khớp mật mã và điều khiển servo mở cửa.
Trạng thái và sự kiện được đẩy lên dashboard Node-RED, Google Sheets và Telegram.

![Kiến trúc](https://img.shields.io/badge/IoT-4%20t%E1%BA%A7ng-005baa) ![ESP32](https://img.shields.io/badge/ESP32-Arduino-blue) ![MediaPipe](https://img.shields.io/badge/MediaPipe-0.10.21-green) ![MQTT](https://img.shields.io/badge/MQTT-HiveMQ-orange)

---

## Kiến trúc 4 tầng

| Tầng | Thành phần |
|---|---|
| 1. Cảm biến – chấp hành | ESP32-CAM (camera OV2640), cảm biến IR, ESP32 DevKit, servo 180°, OLED SSD1306, còi |
| 2. Mạng | Wi-Fi 2,4 GHz, MQTT broker `broker.hivemq.com:1883` |
| 3. Xử lý | Khối AI trên laptop (OpenCV, MediaPipe Hands, Debounce FSM), firmware ESP32 xác thực mã, Node-RED |
| 4. Ứng dụng | Dashboard Node-RED, Google Sheets/Drive (Apps Script), Telegram bot |

Luồng một lần mở khóa:

```
Giữ tay trước IR 5 s → ESP32 thức → AI bật camera
Cử chỉ → MediaPipe → phân loại → Debounce FSM → /sym ( . - / # )
ESP32 giải mã → so mã (thời gian hằng) → servo mở → /event UNLOCK
Node-RED cập nhật dashboard + ghi Sheets, Telegram báo "Cửa đã MỞ"
5 s sau tự khóa lại
```

## Tính năng

- Nhận diện 7 cử chỉ, chống rung bằng Debounce FSM (giữ ≥ 350 ms và ≥ 4 khung, nắm tay để nhả).
- Tự tăng sáng khi thiếu sáng (gamma + CLAHE) và tự bật đèn flash ESP32-CAM.
- Cảm biến IR quản lý phiên nhập: giữ tay 5 s để thức, 30 s không nhập thì ngủ, mỗi phiên tối đa 60 s. Khi ngủ ESP32 bỏ qua mọi ký hiệu.
- Sai 3 lần thì khóa tạm 30 s, nhân đôi mỗi lần, tối đa 5 phút.
- Nhập dự phòng bằng nút Morse hoặc Serial Monitor khi không có camera.
- Chế độ vắng nhà: có người trước cửa thì báo INTRUDER và tự chụp ảnh.
- Dashboard web, nhật ký Google Sheets, ảnh lưu Google Drive, Telegram bot có xác nhận 2 bước khi mở khóa từ xa.
- Bản mô phỏng đầy đủ trên Wokwi.

## Bộ cử chỉ

| Cử chỉ | Tư thế tay | Ký hiệu | Ý nghĩa |
|---|---|---|---|
| ONE | Chỉ duỗi ngón trỏ | `.` | Chấm |
| TWO | Ngón trỏ + giữa (chữ V) | `-` | Gạch |
| OPEN | Xòe bàn tay | `/` | Hết một chữ |
| THUMB_UP | Giơ ngón cái (giữ 700 ms) | `#` | Gửi mã |
| THREE | Trỏ + giữa + áp út | `<` | Xóa ký hiệu cuối |
| ROCK | Trỏ + út (giữ 700 ms) | `C` | Xóa hết |
| FIST | Nắm tay | – | Nghỉ giữa hai ký hiệu |

Mã mặc định **SOS**: `... / --- / ... #` (sau mỗi cử chỉ nắm tay một nhịp).

## Cấu trúc thư mục

```
ai-morse-lock/ai-morse-lock/
├── firmware/                 ESP32 khóa cửa
│   ├── sketch/sketch.ino     firmware chính (WOKWI 0 = mạch thật, 1 = Wokwi)
│   ├── diagram.json          mạch Wokwi
│   ├── libraries.txt         thư viện Wokwi
│   └── platformio.ini
├── esp32cam_stream/          ESP32-CAM phát MJPEG + điều khiển flash (bản đang dùng)
├── esp32cam/                 bản ESP32-CAM cũ
├── ai/
│   ├── morse_ai.py           chương trình nhận diện chính
│   ├── morse_core.py         bảng Morse, phân loại cử chỉ, Debounce FSM
│   ├── hand_tracker.py       MediaPipe Hands
│   ├── lowlight.py           tăng sáng, điều khiển flash
│   ├── telegram_bot.py       Telegram bot
│   ├── collect_data.py       thu dữ liệu cử chỉ
│   ├── train_gesture.py      huấn luyện Random Forest / MLP
│   ├── gesture_features.py   53 đặc trưng từ 21 điểm mốc
│   ├── config.py             broker, topic, token
│   ├── TRAIN.md              hướng dẫn thu dữ liệu và train
│   └── requirements.txt
├── nodered/flows.json        luồng Node-RED (Import vào Node-RED)
└── google_sheets/
    ├── Code.gs               Apps Script ghi Sheets/Drive
    └── HUONG_DAN.md
```

## Phần cứng

ESP32 DevKit V1 30 chân, ESP32-CAM AI-Thinker + đế ESP32-CAM-MB, OLED 0,96" I2C, module IR tránh vật cản, module còi 3 chân, servo 180° (SG90/MG90S), tụ 470 µF, breadboard.

| Chân ESP32 | Nối tới |
|---|---|
| GPIO18 | Servo (tín hiệu) |
| GPIO21 / GPIO22 | OLED SDA / SCL |
| GPIO25 | Còi I/O |
| GPIO34 | IR OUT |
| GPIO2 | LED trên bo (báo mở khóa) |
| VIN / 3V3 / GND | 5 V cho servo, 3,3 V cho OLED, IR, còi, chung GND |

Servo nên có nguồn 5 V đủ dòng, tụ 470 µF sát servo và nối chung GND với ESP32.

## Cài đặt và chạy

### 1. Firmware ESP32

- Arduino IDE, board **ESP32 Dev Module**, cài thư viện: PubSubClient, ArduinoJson, Adafruit SSD1306, Adafruit GFX, ESP32Servo.
- Chép `firmware/sketch/secrets.example.h` thành `secrets.h` cùng thư mục, điền Wi-Fi 2,4 GHz vào đó.
- Mở `firmware/sketch/sketch.ino`, chọn `WOKWI 0`.
- Nạp code, nếu báo "Wrong boot mode" thì giữ nút BOOT khi IDE hiện `Connecting...`.
- Serial Monitor 115200: gõ `help` để xem lệnh (`unlock`, `lock`, `setcode ABC`, `goc 45`, hoặc chuỗi `... --- ...#`).

Mô phỏng: tạo dự án ESP32 trên [Wokwi](https://wokwi.com), chép `sketch.ino` (đặt `WOKWI 1`), `diagram.json`, `libraries.txt`.

### 2. ESP32-CAM

Chép `esp32cam_stream/secrets.example.h` thành `secrets.h` rồi điền Wi-Fi (cùng mạng với laptop). Mở `esp32cam_stream/esp32cam_stream.ino`, board **AI Thinker ESP32-CAM**, nạp qua đế MB. Serial in IP, ví dụ `172.20.10.3`.

| Đường dẫn | Chức năng |
|---|---|
| `http://<IP>:81/stream` | Luồng MJPEG cho AI |
| `http://<IP>/capture` | Chụp 1 ảnh |
| `http://<IP>/led?v=0..255` | Đèn flash |
| `http://<IP>/status` | Trạng thái |

### 3. Khối AI (Python 3.10)

```bash
cd ai-morse-lock/ai-morse-lock/ai
pip install -r requirements.txt
python morse_ai.py --src http://<IP-ESP32-CAM>:81/stream --no-flip
```

- Dùng webcam laptop: `python morse_ai.py --src 0`
- Thử nhanh không cần IR: thêm `--no-ir-gate --no-standby`
- Tắt đèn flash: `--no-flash`
- Windows báo `WinError 4551` (Smart App Control chặn DLL): giữ đúng `mediapipe==0.10.21`.

Huấn luyện bộ phân loại riêng (xem `ai/TRAIN.md`):

```bash
python collect_data.py --src http://<IP-ESP32-CAM>:81/stream --no-flip
python train_gesture.py
```

### 4. Telegram bot

Tạo bot bằng @BotFather, lấy chat id bằng lệnh `/myid`. Chép `ai/secrets_local.example.py` thành `ai/secrets_local.py` rồi điền token và chat id, hoặc đặt biến môi trường:

```bat
set TELEGRAM_TOKEN=<token của bot>
set TELEGRAM_CHAT_IDS=<chat id>
python telegram_bot.py
```

Lệnh: `/status` `/unlock` `/lock` `/setcode` `/away on|off` `/reset` `/silence` `/snap` `/log` `/morse` `/myid`.

### 5. Node-RED dashboard

```bash
npm install -g --unsafe-perm node-red
cd %USERPROFILE%\.node-red
npm install node-red-dashboard
node-red
```

Mở `http://127.0.0.1:1880`, Menu → Import → chọn `nodered/flows.json` → Deploy. Dashboard ở `http://127.0.0.1:1880/ui`.
Sửa node **⚙ CẤU HÌNH** để dán `SHEET_URL` của Apps Script.

### 6. Google Sheets

Tạo Google Sheet → Tiện ích mở rộng → Apps Script → dán `google_sheets/Code.gs` → chạy hàm `caiDat()` một lần → Triển khai dạng Web App, quyền truy cập **Bất kỳ ai**. Chi tiết trong `google_sheets/HUONG_DAN.md`.

## Thông tin bí mật

Token Telegram và mật khẩu Wi-Fi không nằm trong mã nguồn. Chúng được đặt trong các file riêng trên máy và đã có trong `.gitignore`, nên không bị đẩy lên GitHub:

| File trên máy | Chép từ | Nội dung |
|---|---|---|
| `firmware/sketch/secrets.h` | `secrets.example.h` | Wi-Fi cho ESP32 |
| `esp32cam_stream/secrets.h` | `secrets.example.h` | Wi-Fi cho ESP32-CAM |
| `ai/secrets_local.py` | `secrets_local.example.py` | Token Telegram, chat id |

Ảnh camera chụp (`ai/captures/`) và nhật ký CSV của Node-RED cũng không được đẩy lên.

## MQTT

Tiền tố: `huitn01/morselock/door01`

| Topic | Chiều | Nội dung |
|---|---|---|
| `/sym` | AI → ESP32 | Ký hiệu `. - / # < C` |
| `/cmd` | Ứng dụng → ESP32 | JSON `{cmd, token, by, ...}` |
| `/state` | ESP32 → tất cả | Trạng thái (retained, 10 s gửi lại) |
| `/event` | ESP32 → tất cả | Sự kiện UNLOCK, WRONG_CODE, LOCKOUT, INTRUDER... |
| `/status` | ESP32 | online / offline (LWT) |
| `/snapshot/<lý do>` | AI → ứng dụng | Ảnh JPEG |
| `/ai/cmd`, `/ai/status` | Ứng dụng ↔ AI | Yêu cầu chụp ảnh, trạng thái AI |

## Bảo mật và hạn chế

- Xác thực luôn chạy trên ESP32, so mã bằng hàm thời gian hằng, khóa tạm lũy tiến, lệnh `/cmd` phải có token.
- Telegram chỉ phục vụ chat id trong danh sách trắng, `/unlock` cần bấm xác nhận.
- Broker công cộng không có TLS, chỉ dùng cho học tập. Triển khai thật cần broker riêng có TLS, tài khoản và ACL theo topic.
- Mật mã lưu dạng rõ trong NVS. Hướng phát triển: băm có muối, mã hóa flash, suy luận AI tại biên, cập nhật OTA.

## Giấy phép

Mã nguồn phục vụ mục đích học tập trong học phần IT4735 – HUIT.
