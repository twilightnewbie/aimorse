"""Cau hinh chung cho AI app + Telegram bot. Co the ghi de bang bien moi truong."""
import os
import uuid

BROKER = os.getenv("MQTT_HOST", "broker.hivemq.com")
PORT = int(os.getenv("MQTT_PORT", "1883"))
DEVICE_ID = os.getenv("DEVICE_ID", "door01")
BASE = f"huitn01/morselock/{DEVICE_ID}"          # phai trung TOPIC_BASE trong sketch.ino

T_CMD = BASE + "/cmd"            # -> ESP32: lenh JSON (unlock/lock/setcode/away/reset/silence/status)
T_SYM = BASE + "/sym"            # -> ESP32: ky hieu Morse . - / # < C
T_STATE = BASE + "/state"        # <- ESP32: trang thai JSON (retained)
T_EVENT = BASE + "/event"        # <- ESP32: su kien JSON
T_STATUS = BASE + "/status"      # <- ESP32: online/offline (LWT)
T_SNAPSHOT = BASE + "/snapshot"  # <- AI: anh JPEG, topic con = ly do
T_AI_CMD = BASE + "/ai/cmd"      # -> AI: "snap[:ai_do]"
T_AI_STATUS = BASE + "/ai/status"

CMD_TOKEN = os.getenv("CMD_TOKEN", "n01-secret")  # phai trung CMD_TOKEN trong sketch.ino

try:                                   # token that de trong secrets_local.py (KHONG push len GitHub)
    import secrets_local as _S
except ImportError:
    _S = None
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", getattr(_S, "TELEGRAM_TOKEN", "")).strip()     # token tu @BotFather
TELEGRAM_CHAT_IDS = os.getenv("TELEGRAM_CHAT_IDS", getattr(_S, "TELEGRAM_CHAT_IDS", ""))   # vd "123456789,987654321" (lay bang /myid)
ALLOWED_CHAT_IDS = {int(x) for x in TELEGRAM_CHAT_IDS.replace(" ", "").split(",") if x.strip()}

# Su kien ESP32 ma AI tu chup anh gui len
SNAP_EVENTS = {"WRONG_CODE", "LOCKOUT", "FORCED_OPEN", "INTRUDER"}


def make_mqtt(prefix: str):
    """Tao paho client tuong thich paho-mqtt 1.x va 2.x."""
    import paho.mqtt.client as mqtt
    cid = f"{prefix}-{uuid.uuid4().hex[:8]}"
    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
    return mqtt.Client(client_id=cid)


def rc_ok(rc) -> bool:
    return int(getattr(rc, "value", rc)) == 0
