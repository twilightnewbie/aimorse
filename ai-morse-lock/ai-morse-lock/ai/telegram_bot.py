"""
AI MORSE LOCK - Telegram Bot (tang Application)
- Nhan thong bao su kien + anh chup tu AI khi nhap sai / cay cua / co nguoi luc vang nha
- Dieu khien tu xa: mo/khoa, doi ma, che do vang nha, reset lockout, chup anh, xem log

Chay:  dien TELEGRAM_TOKEN + TELEGRAM_CHAT_IDS trong config.py (hoac bien moi truong) roi: python telegram_bot.py
       (chua biet chat id -> chay bot, nhan /myid)
"""
import json
import re
import secrets
import threading
import time
from collections import deque

import requests

import config as C
from morse_core import encode

if not C.TELEGRAM_TOKEN:
    raise SystemExit("Chua dat TELEGRAM_TOKEN (lay tu @BotFather).")

API = f"https://api.telegram.org/bot{C.TELEGRAM_TOKEN}/"
http = requests.Session()
state = {"st": {}, "esp": "?", "ai": "?"}
log = deque(maxlen=20)
pending_unlock = {}          # chat_id -> (nonce, han)

EVENT_TEXT = {
    "UNLOCK": "🔓 Cửa đã <b>MỞ</b>",
    "LOCK": "🔒 Cửa đã khóa",
    "WRONG_CODE": "⚠️ Nhập <b>sai mã</b>",
    "LOCKOUT": "🚨 <b>KHÓA TẠM</b> do nhập sai nhiều lần",
    "LOCKOUT_END": "✅ Hết thời gian khóa tạm",
    "LOCKOUT_RESET": "♻️ Đã reset khóa tạm",
    "FORCED_OPEN": "🚨🚨 <b>CỬA BỊ MỞ KHI ĐANG KHÓA</b> (nghi cạy cửa)!",
    "DOOR_LEFT_OPEN": "🚪 Cửa mở quá lâu",
    "INTRUDER": "👀 <b>Có người trước cửa</b> khi đang vắng nhà",
    "CODE_CHANGED": "🔑 Đã đổi mã mở khóa",
    "CODE_INVALID": "❌ Mã mới không hợp lệ",
    "AUTH_FAIL": "⛔ Lệnh điều khiển sai token",
    "LOCK_DENIED_DOOR_OPEN": "⚠️ Không khóa được: cửa đang mở",
    "AWAY_ON": "🛡 Bật chế độ vắng nhà",
    "AWAY_OFF": "🏠 Tắt chế độ vắng nhà",
    "ALARM_SILENCED": "🔕 Đã tắt còi",
    "BOOT": "⚡ ESP32 khởi động",
    "SYM_NO_PRESENCE": "🛑 Đã chặn ký hiệu mở khóa gửi qua mạng khi <b>không có người trước cửa</b> (nghi dò mã từ xa)",
}
SRC_TEXT = {"gesture": "cử chỉ AI", "key": "nút Morse", "serial": "Serial", "exit": "nút EXIT bên trong",
            "auto": "tự động", "nodered": "Node-RED"}


# ---------------------------------------------------------------- Telegram API
def tg(method, **params):
    try:
        r = http.post(API + method, json=params, timeout=35)
        return r.json()
    except Exception as e:
        print("[TG] loi", method, e)
        return {}


def send(chat, text, kb=None):
    p = {"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if kb:
        p["reply_markup"] = kb
    return tg("sendMessage", **p)


def send_photo(chat, jpg, caption):
    try:
        http.post(API + "sendPhoto", data={"chat_id": chat, "caption": caption, "parse_mode": "HTML"},
                  files={"photo": ("snap.jpg", jpg, "image/jpeg")}, timeout=30)
    except Exception as e:
        print("[TG] loi gui anh", e)


def broadcast(text, kb=None):
    for c in C.ALLOWED_CHAT_IDS:
        send(c, text, kb)


def menu():
    away = state["st"].get("away")
    return {"inline_keyboard": [
        [{"text": "🔓 Mở khóa", "callback_data": "unlock"}, {"text": "🔒 Khóa", "callback_data": "lock"}],
        [{"text": "📊 Trạng thái", "callback_data": "status"}, {"text": "📷 Chụp ảnh", "callback_data": "snap"}],
        [{"text": "🏠 Tắt vắng nhà" if away else "🛡 Bật vắng nhà", "callback_data": "away_off" if away else "away_on"},
         {"text": "♻️ Reset lockout", "callback_data": "reset"}],
        [{"text": "🔕 Tắt còi", "callback_data": "silence"}, {"text": "📜 Nhật ký", "callback_data": "log"}],
    ]}


def status_text():
    s = state["st"]
    if not s:
        return f"Chưa có dữ liệu từ ESP32 (ESP32: {state['esp']})."
    lock = "🔒 ĐANG KHÓA" if s.get("lock") == "LOCKED" else "🔓 ĐANG MỞ"
    lines = [
        f"<b>{lock}</b>",
        f"🚪 Cửa: <b>{'MỞ' if s.get('door') == 'OPEN' else 'ĐÓNG'}</b>",
        f"👀 PIR: {'có người' if s.get('presence') else 'không có người'}",
        f"🛡 Vắng nhà: {'BẬT' if s.get('away') else 'TẮT'}",
        f"✋ Đang nhập: <code>{s.get('input', '')}{(' [' + s['sym'] + ']') if s.get('sym') else ''}</code>",
        f"❌ Sai: {s.get('fails', 0)}/{s.get('maxFails', 3)}   ⏳ Khóa tạm: {s.get('lockout', 0)}s",
        f"🔑 Độ dài mã: {s.get('codeLen', '?')}   📶 {s.get('rssi', '?')} dBm   ⏱ {s.get('up', 0)}s",
        f"🖥 ESP32: {state['esp']}   🤖 AI: {state['ai']}",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- MQTT
mq = C.make_mqtt("n01-bot")


def cmd(c, chat_name, **kw):
    mq.publish(C.T_CMD, json.dumps({"cmd": c, "token": C.CMD_TOKEN, "by": f"telegram:{chat_name}", **kw}), qos=1)


def on_connect(client, userdata, flags, rc, *a):
    if C.rc_ok(rc):
        client.subscribe([(C.T_STATE, 1), (C.T_EVENT, 1), (C.T_STATUS, 1), (C.T_AI_STATUS, 1), (C.T_SNAPSHOT + "/#", 1)])
        print(f"[MQTT] da ket noi {C.BROKER}  base={C.BASE}")


def on_message(client, userdata, msg):
    t = msg.topic
    try:
        if t == C.T_STATE:
            state["st"] = json.loads(msg.payload)
        elif t == C.T_STATUS:
            new = msg.payload.decode()
            if state["esp"] not in ("?", new):
                broadcast("🟢 ESP32 đã kết nối lại" if new == "online" else "🔴 <b>ESP32 mất kết nối!</b>")
            state["esp"] = new
        elif t == C.T_AI_STATUS:
            state["ai"] = msg.payload.decode()
        elif t.startswith(C.T_SNAPSHOT + "/"):
            reason = t.rsplit("/", 1)[1]
            for c in C.ALLOWED_CHAT_IDS:
                send_photo(c, msg.payload, f"📷 Ảnh camera AI — <b>{reason.upper()}</b> — {time.strftime('%H:%M:%S %d/%m')}")
        elif t == C.T_EVENT:
            e = json.loads(msg.payload)
            typ, src, val = e.get("type", "?"), e.get("src", ""), e.get("val")
            log.appendleft(f"{time.strftime('%d/%m %H:%M:%S')}  {typ}  {src}")
            if typ in ("DOOR_OPEN", "DOOR_CLOSED", "PRESENCE"):
                return                                   # khong spam
            txt = EVENT_TEXT.get(typ, f"ℹ️ {typ}")
            if src:
                txt += f" — nguồn: <i>{SRC_TEXT.get(src, src)}</i>"
            if typ == "WRONG_CODE" and val is not None:
                txt += f" (lần {val}/{state['st'].get('maxFails', 3)})"
            if typ == "LOCKOUT" and val is not None:
                txt += f" trong {val}s"
            if typ == "DOOR_LEFT_OPEN" and val is not None:
                txt += f" ({val}s)"
            broadcast(txt, menu() if typ in ("FORCED_OPEN", "INTRUDER", "LOCKOUT") else None)
    except Exception as ex:
        print("[MQTT] loi:", ex)


mq.on_connect = on_connect
mq.on_message = on_message
mq.reconnect_delay_set(1, 10)
mq.connect_async(C.BROKER, C.PORT, keepalive=30)
mq.loop_start()


# ---------------------------------------------------------------- xu ly lenh
HELP = ("<b>AI Morse Smart Lock — N01</b>\n"
        "/status – trạng thái\n/unlock – mở khóa (có xác nhận)\n/lock – khóa\n"
        "/setcode ABC – đổi mã (A-Z, 0-9, tối đa 8)\n/away on|off – chế độ vắng nhà\n"
        "/reset – reset khóa tạm\n/silence – tắt còi\n/snap – chụp ảnh camera AI\n"
        "/log – nhật ký\n/morse ABC – xem mã Morse\n/myid – xem chat id")


def handle(chat, name, text):
    parts = text.strip().split(maxsplit=1)
    c = parts[0].split("@")[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    if c == "/myid":
        return send(chat, f"Chat id của bạn: <code>{chat}</code>")
    if chat not in C.ALLOWED_CHAT_IDS:
        return send(chat, f"⛔ Chưa được cấp quyền. Thêm <code>{chat}</code> vào TELEGRAM_CHAT_IDS rồi chạy lại bot.")
    if c in ("/start", "/help", "/menu"):
        send(chat, HELP, menu())
    elif c == "/status":
        mq.publish(C.T_CMD, json.dumps({"cmd": "status"}), qos=1)
        time.sleep(0.8)
        send(chat, status_text(), menu())
    elif c == "/unlock":
        ask_unlock(chat)
    elif c == "/lock":
        cmd("lock", name)
        send(chat, "Đã gửi lệnh khóa.")
    elif c == "/setcode":
        code = arg.upper()
        tg("deleteMessage", chat_id=chat, message_id=CURRENT_MSG.get(chat))   # xoa tin chua ma
        if not re.fullmatch(r"[A-Z0-9]{1,8}", code):
            return send(chat, "Mã không hợp lệ. Ví dụ: <code>/setcode SOS</code>")
        cmd("setcode", name, code=code)
        send(chat, f"Đã gửi mã mới ({len(code)} ký tự). Morse: <code>{encode(code)}</code>")
    elif c == "/away":
        on = arg.lower() not in ("off", "0", "tat")
        cmd("away", name, on=on)
        send(chat, f"Chế độ vắng nhà: {'BẬT' if on else 'TẮT'}")
    elif c == "/reset":
        cmd("reset", name)
        send(chat, "Đã reset khóa tạm.")
    elif c == "/silence":
        cmd("silence", name)
    elif c == "/snap":
        mq.publish(C.T_AI_CMD, "snap:telegram", qos=1)
        send(chat, "Đang chụp... (cần morse_ai.py đang chạy)")
    elif c == "/log":
        send(chat, "<b>Nhật ký</b>\n<code>" + ("\n".join(log) or "(trống)") + "</code>")
    elif c == "/morse":
        send(chat, f"<code>{encode(arg)}</code>" if arg else "Ví dụ: /morse SOS")
    else:
        send(chat, HELP, menu())


def ask_unlock(chat):
    nonce = secrets.token_hex(4)
    pending_unlock[chat] = (nonce, time.time() + 30)
    send(chat, "Xác nhận <b>MỞ KHÓA</b> cửa? (30s)", {"inline_keyboard": [[
        {"text": "✅ Mở", "callback_data": f"unlock_ok:{nonce}"}, {"text": "❌ Hủy", "callback_data": "cancel"}]]})


def handle_callback(cb):
    chat = cb["message"]["chat"]["id"]
    name = cb["from"].get("first_name", "user")
    data = cb.get("data", "")
    tg("answerCallbackQuery", callback_query_id=cb["id"])
    if chat not in C.ALLOWED_CHAT_IDS:
        return
    if data == "unlock":
        ask_unlock(chat)
    elif data.startswith("unlock_ok:"):
        nonce, exp = pending_unlock.pop(chat, (None, 0))
        if nonce and data.endswith(nonce) and time.time() < exp:
            cmd("unlock", name)
            send(chat, "🔓 Đã gửi lệnh mở khóa.")
        else:
            send(chat, "Yêu cầu đã hết hạn, bấm Mở khóa lại.")
    elif data == "cancel":
        pending_unlock.pop(chat, None)
        send(chat, "Đã hủy.")
    elif data == "lock":
        handle(chat, name, "/lock")
    elif data == "status":
        handle(chat, name, "/status")
    elif data == "snap":
        handle(chat, name, "/snap")
    elif data in ("away_on", "away_off"):
        handle(chat, name, "/away " + data.split("_")[1])
    elif data == "reset":
        handle(chat, name, "/reset")
    elif data == "silence":
        handle(chat, name, "/silence")
    elif data == "log":
        handle(chat, name, "/log")


CURRENT_MSG = {}


def main():
    me = tg("getMe")
    print("[TG] bot:", me.get("result", {}).get("username"), " chat cho phep:", C.ALLOWED_CHAT_IDS or "(chua co - dung /myid)")
    tg("setMyCommands", commands=[{"command": c, "description": d} for c, d in [
        ("status", "Trạng thái khóa"), ("unlock", "Mở khóa"), ("lock", "Khóa"), ("setcode", "Đổi mã"),
        ("away", "Chế độ vắng nhà on/off"), ("snap", "Chụp ảnh"), ("log", "Nhật ký"), ("reset", "Reset khóa tạm"),
        ("myid", "Xem chat id")]])
    if C.ALLOWED_CHAT_IDS:
        threading.Timer(3, lambda: broadcast("🤖 Bot AI Morse Lock đã chạy.", menu())).start()
    offset = 0
    while True:
        r = tg("getUpdates", offset=offset, timeout=25, allowed_updates=["message", "callback_query"])
        for u in r.get("result", []):
            offset = u["update_id"] + 1
            try:
                if "callback_query" in u:
                    handle_callback(u["callback_query"])
                elif "message" in u and "text" in u["message"]:
                    m = u["message"]
                    CURRENT_MSG[m["chat"]["id"]] = m["message_id"]
                    handle(m["chat"]["id"], m["from"].get("first_name", "user"), m["text"])
            except Exception as ex:
                print("[TG] loi xu ly:", ex)
        if not r.get("ok", False):
            time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        mq.loop_stop()
