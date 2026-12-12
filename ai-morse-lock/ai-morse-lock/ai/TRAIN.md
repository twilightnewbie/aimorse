# Thiếu sáng + train lại bộ phân loại cử chỉ

## Chạy ngay (không cần dataset)
`python morse_ai.py --src http://172.20.10.3:81/stream --no-flip`
- Ảnh tối (độ sáng < 90) → tự tăng sáng (gamma + CLAHE + khử nhiễu). Dòng dưới cửa sổ hiện `sang 35 +tang x2.4`.
- Dùng ESP32-CAM → tự bật đèn flash khi tối (`den 120`). Tắt: thêm `--no-flash`. Cần nạp lại `esp32cam_stream.ino` mới.
- Tắt tăng sáng: `--enhance off`; luôn bật: `--enhance on`.

## Train lại (dataset của nhóm)
1. Thu dữ liệu (cùng camera sẽ demo):
   `python collect_data.py --src http://172.20.10.3:81/stream --no-flip`
   - Phím `1..8` chọn cử chỉ, `SPACE` bắt đầu/dừng ghi, `d` xóa 20 mẫu cuối, `q` lưu & thoát.
   - Mỗi cử chỉ ~200 mẫu: **một nửa đủ sáng, một nửa thiếu sáng** (tắt bớt đèn), xa/gần, nghiêng tay, cả 2 tay.
   - Nhãn 8 `OTHER`: tư thế tay bất kỳ khác (giúp model biết từ chối).
   - Dữ liệu lưu `dataset/gestures.csv` (chạy nhiều lần thì cộng dồn).
2. Train: `python train_gesture.py`
   → in độ chính xác (chung + riêng mẫu thiếu sáng), lưu `models/gesture_clf.joblib` và `models/confusion_matrix.png`.
3. Chạy lại `morse_ai.py`: có file model thì tự dùng (dòng dưới hiện `ONE 97%`), không có thì dùng luật hình học.
