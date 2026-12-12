/*
 * AI MORSE SMART LOCK - ESP32 firmware (Wokwi + phan cung that)
 * Do an IoT - De tai 09 - Nhom N01 - HUIT
 *
 * Tang 1 Sensing : PIR (IR), cong tac tu cua (reed), nut Morse, nut EXIT
 * Tang 1 Actuator: Servo (chot khoa) + Relay (solenoid), OLED, Buzzer, LED
 * Tang 2 Network : Wi-Fi + MQTT (PubSubClient)
 * Tang 3/4       : AI (PC) gui ky hieu Morse qua MQTT, Node-RED + Telegram
 *
 * Ma Morse duoc giai & xac thuc TAI ESP32 (PC khong biet mat khau).
 * Nguon nhap: cu chi AI (MQTT /sym), nut Morse vat ly, Serial Monitor.
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <ESP32Servo.h>
#if __has_include(<esp_arduino_version.h>)
#include <esp_arduino_version.h>
#endif
#ifndef ESP_ARDUINO_VERSION_MAJOR
#define ESP_ARDUINO_VERSION_MAJOR 2
#endif

// ===================== CAU HINH =====================
#define WOKWI         0              // 1 = chay Wokwi | 0 = nap vao ESP32 that
#if WOKWI
#define WIFI_SSID     "Wokwi-GUEST"
#define WIFI_PASS     ""
#define WIFI_CHANNEL  6
#else
#if __has_include("secrets.h")
#include "secrets.h"                  // WIFI_SSID, WIFI_PASS that - file rieng, KHONG push len GitHub
#endif
#ifndef WIFI_SSID
#define WIFI_SSID     "TEN_WIFI_2.4GHz"  // ESP32 khong bat duoc wifi 5GHz (hoac tao secrets.h tu secrets.example.h)
#define WIFI_PASS     "MAT_KHAU_WIFI"
#endif
#define WIFI_CHANNEL  0
#endif
// --- tuy linh kien that ---
#define PIR_ACTIVE_LOW   1   // 1 neu dung module IR tranh vat can (OUT = LOW khi co vat)
#define RELAY_ACTIVE_LOW 0   // 1 neu module relay kich muc thap
// Chi nhan ky hieu Morse qua MQTT (cu chi AI) khi IR vua thay nguoi truoc cua -> chong do ma tu xa
#define REQUIRE_PRESENCE (!WOKWI)
#define PRESENCE_WINDOW_MS 10000UL
#define USE_DOOR_SENSOR  0   // 0 neu khong co cong tac cua (luon coi la cua dong)
// Servo: 0 = servo 180 do (quay toi goc 0/90) | 1 = servo 360 do (quay lien tuc): quay 1 doan ngan roi dung
#define SERVO_360        0     // 0 = servo 180 do (SG90/MG90S thuong) | 1 = servo 360 do quay lien tuc
#define SERVO_LOCK_DEG   0     // goc servo khi KHOA
#define SERVO_OPEN_DEG   90    // goc servo khi MO. Gat sai chieu -> doi 2 so nay cho nhau (vd 90 va 0)
#define SERVO_FULL_TURN  1     // 1 = cua xoay: mo khoa -> quay du 1 vong 360 do roi dung, khoa lai khong quay | 0 = quay di/ve
#define SERVO_TURN_MS    700   // thoi gian quay du 1 vong (o toc do SERVO_SPEED) -> do bang lenh Serial "spin 700" roi chinh
#define SERVO_SPIN_MS    400   // thoi gian quay moi lan mo/khoa -> chinh cho vua 1 hanh trinh chot
#define SERVO_SPEED      90   // 90 = nhanh nhat, toc do on dinh nhat. Quay nguoc chieu -> doi thanh -90
#define SERVO_BRAKE_MS   150   // giu xung trung tinh sau khi quay de phanh, dung gon hon
#define SERVO_TRIM       0     // luc phanh ma servo van nhich -> chinh +-1..5 (moi don vi 10 us)
// Buzzer: 0 = buzzer thu dong (Wokwi, phat not) | 1 = module active kich muc CAO | 2 = module active kich muc THAP
#if WOKWI
#define BUZZER_MODE      0
#else
#define BUZZER_MODE      2   // module xanh 3 chan: neu keu lien tuc khi khong lam gi -> doi thanh 1
#endif
#define MQTT_HOST     "broker.hivemq.com"
#define MQTT_PORT     1883
#define DEVICE_ID     "door01"
#define TOPIC_BASE    "huitn01/morselock/" DEVICE_ID
#define CMD_TOKEN     "n01-secret"  // phai trung voi ai/config.py + Node-RED
#define DEFAULT_CODE  "SOS"          // ... --- ...
#define MASK_INPUT    0              // 1 = hien '*' thay vi chu da nhap

// ===================== CHAN =====================
#define PIN_SERVO   18
#define PIN_RELAY   19
#define PIN_BUZZER  25
#if WOKWI
#define PIN_LED_G   26
#else
#define PIN_LED_G   2    // LED xanh co san tren board ESP32 = bao MO KHOA
#endif
#define PIN_LED_R   27
#define PIN_PIR     34
#define PIN_KEY     32   // nut Morse (keo len, nhan = LOW)
#define PIN_EXIT    33   // nut mo tu ben trong
#define PIN_DOOR    14   // reed: dong cua = LOW

// ===================== THOI GIAN =====================
const uint32_t DOT_MAX_MS        = 300;    // nhan < 300ms = dot, >= = dash
const uint32_t CLEAR_HOLD_MS     = 2000;   // giu nut > 2s = xoa
const uint32_t LETTER_GAP_MS     = 1000;   // nha nut > 1s = het 1 chu
const uint32_t SUBMIT_GAP_MS     = 2500;   // nha nut > 2.5s = gui ma
const uint32_t SESSION_TIMEOUT   = 60000;  // bat dau nhap -> co 60s de nhap xong (het gio -> xoa + ngu)
const uint32_t IR_CONFIRM_MS     = 5000;   // vat dung truoc IR lien tuc 5s -> xac nhan co nguoi, thuc day
const uint32_t AWAKE_IDLE_MS     = 30000;  // thuc day ma 30s khong nhap -> ngu
const uint32_t UNLOCK_HOLD_MS    = 5000;   // mo khoa ma khong mo cua -> tu khoa
const uint32_t RELOCK_DELAY_MS   = 1500;   // dong cua xong -> khoa sau 1.5s
const uint32_t DOOR_ALARM_MS     = 20000;  // cua mo qua 20s -> canh bao
const uint32_t PRESENCE_EVT_MS   = 30000;  // chong spam su kien PIR
const uint32_t SCREEN_SLEEP_MS   = 0;      // 0 = OLED luon sang | vd 60000 = tat sau 60s khong dung
const uint8_t  MAX_FAILS         = 3;
const uint32_t LOCKOUT_BASE_MS   = 30000;  // 30s, 60s, 120s ... toi da 5 phut
const uint32_t LOCKOUT_MAX_MS    = 300000;
const uint8_t  MAX_CODE_LEN      = 8;
const uint8_t  MAX_INPUT_LEN     = 12;

// ===================== TOPIC =====================
const char* T_CMD    = TOPIC_BASE "/cmd";
const char* T_SYM    = TOPIC_BASE "/sym";
const char* T_STATE  = TOPIC_BASE "/state";
const char* T_EVENT  = TOPIC_BASE "/event";
const char* T_STATUS = TOPIC_BASE "/status";

// ===================== DOI TUONG =====================
Adafruit_SSD1306 oled(128, 64, &Wire, -1);
WiFiClient net;
PubSubClient mqtt(net);
Preferences prefs;
Servo bolt;
#define BUZZ_CH 6   // kenh LEDC rieng (timer 3) -> khong dung timer cua servo

// ===================== TRANG THAI =====================
String   secretCode = DEFAULT_CODE;
String   entered;              // chu da giai
String   curSym;               // ky hieu cua chu dang nhap
uint32_t lastInputMs = 0;
bool     boltLocked = true;
uint32_t unlockedAt = 0;
bool     doorOpenedSinceUnlock = false;
uint32_t doorClosedAt = 0;
bool     doorOpen = false;
uint32_t doorOpenedAt = 0;
uint32_t lastDoorAlarm = 0;
bool     presence = false;
uint32_t lastPresenceEvt = 0;
uint32_t lastPresenceMs = 0;      // lan cuoi IR thay vat
bool     awake = false;           // he thong dang thuc (da xac nhan co nguoi)
bool     irRaw = false;           // IR dang thay vat (chua loc 5s)
uint32_t irSince = 0;             // IR doi trang thai luc nay
bool     needIrClear = false;     // vua ngu ma vat van con -> phai roi di roi quay lai moi thuc
uint32_t inputStartMs = 0;        // bat dau phien nhap (0 = chua nhap)
uint32_t lastNoPresenceEvt = 0;
bool     awayMode = false;
bool     muted = false;
uint8_t  fails = 0;
uint8_t  lockoutCount = 0;
uint32_t lockoutUntil = 0;
uint32_t alarmUntil = 0;
bool     stateDirty = true;
bool     screenOn = true;
uint32_t lastActivity = 0;
String   lastEvent = "BOOT";
bool     bootEventSent = false;
uint32_t flashUntil = 0;       // hieu ung LED khi nhap sai

// Kieu du lieu khai bao TRUOC moi ham (Arduino tu chen prototype len dau file)
struct Note { uint16_t f; uint16_t ms; };     // ms = 0 -> ket thuc

// ===================== MORSE =====================
const char* MORSE_AZ[26] = {".-","-...","-.-.","-..",".","..-.","--.","....","..",".---",
  "-.-",".-..","--","-.","---",".--.","--.-",".-.","...","-","..-","...-",".--","-..-","-.--","--.."};
const char* MORSE_09[10] = {"-----",".----","..---","...--","....-",".....","-....","--...","---..","----."};

char decodeMorse(const String& s) {
  for (int i = 0; i < 26; i++) if (s == MORSE_AZ[i]) return 'A' + i;
  for (int i = 0; i < 10; i++) if (s == MORSE_09[i]) return '0' + i;
  return '?';
}

bool safeEquals(const String& a, const String& b) {   // so sanh thoi gian hang
  uint32_t diff = a.length() ^ b.length();
  size_t n = a.length() > b.length() ? a.length() : b.length();
  for (size_t i = 0; i < n; i++) {
    char x = i < a.length() ? a[i] : 0;
    char y = i < b.length() ? b[i] : 0;
    diff |= (uint8_t)(x ^ y);
  }
  return diff == 0;
}

// ===================== BUZZER (khong chan) =====================
const Note P_DOT[]    = {{1800, 50}, {0, 0}};
const Note P_DASH[]   = {{1200, 150}, {0, 0}};
const Note P_LETTER[] = {{2400, 30}, {0, 0}};
const Note P_OK[]     = {{1500, 90}, {0, 60}, {2000, 90}, {0, 60}, {2600, 160}, {0, 0}};
const Note P_FAIL[]   = {{400, 500}, {0, 0}};
const Note P_DENY[]   = {{300, 120}, {0, 60}, {300, 120}, {0, 0}};
const Note P_LOCK[]   = {{1000, 80}, {0, 0}};
const Note P_SIREN[]  = {{900, 250}, {1500, 250}, {900, 250}, {1500, 250}, {0, 0}};
const Note P_WARN[]   = {{2000, 100}, {0, 100}, {2000, 100}, {0, 100}, {2000, 100}, {0, 0}};

void buzzTone(uint32_t f) {
#if BUZZER_MODE == 0
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWriteTone(PIN_BUZZER, f);
#else
  ledcWriteTone(BUZZ_CH, f);
#endif
#else
  digitalWrite(PIN_BUZZER, (f > 0) ^ (BUZZER_MODE == 2));   // active buzzer: chi bat/tat
#endif
}
void buzzInit() {
#if BUZZER_MODE == 0
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(PIN_BUZZER, 2000, 10, BUZZ_CH);
#else
  ledcSetup(BUZZ_CH, 2000, 10);
  ledcAttachPin(PIN_BUZZER, BUZZ_CH);
#endif
#else
  pinMode(PIN_BUZZER, OUTPUT);
#endif
  buzzTone(0);
}

const Note* pat = nullptr;
uint8_t  patIdx = 0;
uint32_t patStart = 0;

void applyNote() {
  if (!pat || pat[patIdx].ms == 0) { buzzTone(0); pat = nullptr; return; }
  buzzTone(muted ? 0 : pat[patIdx].f);
}
void play(const Note* p) { pat = p; patIdx = 0; patStart = millis(); applyNote(); }
void updateBuzzer() {
  uint32_t now = millis();
  if (pat && now - patStart >= pat[patIdx].ms) { patIdx++; patStart = now; applyNote(); }
  if (!pat && alarmUntil && now < alarmUntil) play(P_SIREN);   // lap coi bao dong
  if (alarmUntil && now >= alarmUntil) alarmUntil = 0;
}

// ===================== TIEN ICH =====================
bool inLockout() { return lockoutUntil && (int32_t)(lockoutUntil - millis()) > 0; }
uint32_t lockoutRemainS() { return inLockout() ? (lockoutUntil - millis() + 999) / 1000 : 0; }
void markDirty() { stateDirty = true; }
void wake() {
  lastActivity = millis();
  if (!screenOn) { oled.ssd1306_command(SSD1306_DISPLAYON); screenOn = true; }
}
void goAwake(const char* src) {                // xac nhan co nguoi -> cho nhap ma
  wake();
  if (awake) return;
  awake = true; presence = true; markDirty();
  Serial.printf("[IR] thuc day (%s): %lus de bat dau nhap, nhap toi da %lus\n", src, AWAKE_IDLE_MS / 1000, SESSION_TIMEOUT / 1000);
  play(P_DOT);
  if (millis() - lastPresenceEvt > PRESENCE_EVT_MS || lastPresenceEvt == 0) {
    lastPresenceEvt = millis();
    publishEvent(awayMode ? "INTRUDER" : "PRESENCE", src, -1);
    if (awayMode) play(P_WARN);
  }
}
void goSleep(const char* why) {
  if (!awake) return;
  awake = false; presence = false;
  clearInput(why);
  inputStartMs = 0;
  if (irRaw) needIrClear = true;              // vat van con truoc IR -> phai roi di roi quay lai
  Serial.printf("[IR] ngu (%s)\n", why);
  markDirty();
}
String shownInput() {
  if (!MASK_INPUT) return entered;
  String s; for (size_t i = 0; i < entered.length(); i++) s += '*';
  return s;
}

void publishEvent(const char* type, const char* src, int val) {
  JsonDocument d;
  d["type"] = type;
  if (src) d["src"] = src;
  if (val >= 0) d["val"] = val;
  d["up"] = millis() / 1000;
  char buf[200];
  serializeJson(d, buf, sizeof(buf));
  Serial.printf("[EVENT] %s\n", buf);
  lastEvent = type;
  if (mqtt.connected()) mqtt.publish(T_EVENT, buf);
  markDirty();
}

void publishState(bool force) {
  static uint32_t lastPub = 0;
  uint32_t now = millis();
  if (!mqtt.connected()) return;
  bool heartbeat = now - lastPub > 10000;
  if (!force && !heartbeat && !stateDirty) return;
  if (!force && !heartbeat && now - lastPub < 150) return;   // gioi han tan suat
  JsonDocument d;
  d["lock"]     = boltLocked ? "LOCKED" : "UNLOCKED";
  d["door"]     = doorOpen ? "OPEN" : "CLOSED";
  d["presence"] = presence;
  d["away"]     = awayMode;
  d["input"]    = shownInput();
  d["sym"]      = curSym;
  d["fails"]    = fails;
  d["maxFails"] = MAX_FAILS;
  d["lockout"]  = lockoutRemainS();
  d["alarm"]    = alarmUntil != 0;
  d["muted"]    = muted;
  d["codeLen"]  = secretCode.length();
  d["last"]     = lastEvent;
  d["rssi"]     = WiFi.RSSI();
  d["up"]       = now / 1000;
  char buf[400];
  serializeJson(d, buf, sizeof(buf));
  mqtt.publish(T_STATE, buf, true);
  lastPub = now;
  stateDirty = false;
}

// ===================== CO CAU CHAP HANH =====================
uint32_t servoStopAt = 0;
uint32_t servoDetachAt = 0;
bool servoInit = false;

void servoSpin(uint32_t ms, int speed) {         // servo 360: quay ms mili-giay roi updateServo() tu dung
  if (!bolt.attached()) bolt.attach(PIN_SERVO, 500, 2400);
  int us = 1500 + speed * 500 / 90;            // 1000..2000 us: do rong xung chuan, servo nao cung nhan
  bolt.writeMicroseconds(us);
  servoStopAt = millis() + ms;
  servoDetachAt = 0;
  Serial.printf("[SERVO] quay %lu ms, xung %d us, attached=%d\n", (unsigned long)ms, us, (int)bolt.attached());
}

void setBolt(bool locked) {
#if SERVO_360
  bool changed = (locked != boltLocked);
  boltLocked = locked;
  if (servoInit && changed) {                  // luc khoi dong khong quay: coi nhu chot dang o vi tri khoa
#if SERVO_FULL_TURN
    if (!locked) servoSpin(SERVO_TURN_MS, SERVO_SPEED);   // mo khoa -> cua xoay 1 vong; khoa lai -> dung yen
#else
    uint32_t dur = SERVO_SPIN_MS;
    if (servoStopAt) dur = SERVO_SPIN_MS - (servoStopAt - millis());   // dang quay do -> quay nguoc dung quang da di
    servoSpin(dur, locked ? SERVO_SPEED : -SERVO_SPEED);
#endif
  }
  servoInit = true;
#else
  boltLocked = locked;
  bolt.write(locked ? SERVO_LOCK_DEG : SERVO_OPEN_DEG);
  Serial.printf("[SERVO] goc %d (%s)\n", locked ? SERVO_LOCK_DEG : SERVO_OPEN_DEG, locked ? "khoa" : "mo");
#endif
  digitalWrite(PIN_RELAY, (locked ? LOW : HIGH) ^ RELAY_ACTIVE_LOW);   // solenoid: cap dien = mo
  markDirty();
}

void clearInput(const char* why) {
  inputStartMs = 0;
  if (entered.length() || curSym.length()) {
    entered = ""; curSym = "";
    if (why) Serial.printf("[INPUT] xoa (%s)\n", why);
    markDirty();
  }
}

void unlockDoor(const char* src) {
  bool was = boltLocked;
  setBolt(false);
  unlockedAt = millis();
  doorOpenedSinceUnlock = doorOpen;
  doorClosedAt = doorOpen ? 0 : millis();
  clearInput(nullptr);
  fails = 0; lockoutCount = 0;
  alarmUntil = 0;
  play(P_OK);
  wake();
  if (was) publishEvent("UNLOCK", src, -1);
}

bool lockDoor(const char* src) {
  if (doorOpen) { play(P_DENY); publishEvent("LOCK_DENIED_DOOR_OPEN", src, -1); return false; }
  if (!boltLocked) { setBolt(true); play(P_LOCK); publishEvent("LOCK", src, -1); }
  return true;
}

void startLockout() {
  lockoutCount++;
  uint32_t dur = LOCKOUT_BASE_MS << (lockoutCount - 1 > 4 ? 4 : lockoutCount - 1);
  if (dur > LOCKOUT_MAX_MS) dur = LOCKOUT_MAX_MS;
  lockoutUntil = millis() + dur;
  fails = 0;
  alarmUntil = millis() + 3000;
  clearInput(nullptr);
  publishEvent("LOCKOUT", nullptr, dur / 1000);
}

void resetLockout(const char* src) {
  lockoutUntil = 0; lockoutCount = 0; fails = 0; alarmUntil = 0;
  publishEvent("LOCKOUT_RESET", src, -1);
}

bool setCode(String c, const char* src) {
  c.trim(); c.toUpperCase();
  if (c.length() < 1 || c.length() > MAX_CODE_LEN) return false;
  for (size_t i = 0; i < c.length(); i++) if (!isalnum((unsigned char)c[i])) return false;
  secretCode = c;
  prefs.putString("code", c);
  publishEvent("CODE_CHANGED", src, c.length());
  return true;
}

// ===================== XU LY MORSE =====================
void finalizeLetter() {
  if (!curSym.length()) return;
  if (entered.length() < MAX_INPUT_LEN) entered += decodeMorse(curSym);
  curSym = "";
  play(P_LETTER);
}

void submitCode(const char* src) {
  finalizeLetter();
  if (!entered.length()) return;
  if (safeEquals(entered, secretCode)) {
    unlockDoor(src);
  } else {
    fails++;
    Serial.printf("[AUTH] sai ma (%u/%u)\n", fails, MAX_FAILS);
    clearInput(nullptr);
    play(P_FAIL);
    flashUntil = millis() + 1000;
    publishEvent("WRONG_CODE", src, fails);
    if (fails >= MAX_FAILS) startLockout();
  }
}

void handleSymbol(char c, const char* src);
struct KeyFSM { bool stable = HIGH, raw = HIGH; uint32_t changed = 0, downAt = 0, upAt = 0;
                bool letterPending = false, submitPending = false, cleared = false; } key;

void handleSymbol(char c, const char* src) {
  if (c == '\r' || c == '\n') return;
  if (strcmp(src, "key") != 0) { key.letterPending = key.submitPending = false; }
  if (strcmp(src, "gesture") != 0) goAwake(src);   // nut / Serial: nguoi o tai cho -> thuc day
  wake();
  if (inLockout()) { if (c == '.' || c == '-') play(P_DENY); return; }
  if (!boltLocked) return;                 // dang mo -> bo qua
  lastInputMs = millis();
  if ((c == '.' || c == '-') && !inputStartMs) inputStartMs = lastInputMs;   // bat dau phien nhap 60s
  switch (c) {
    case '.': case '-':
      if (curSym.length() < 6) { curSym += c; play(c == '.' ? P_DOT : P_DASH); }
      break;
    case '/': case ' ': finalizeLetter(); break;
    case '#': submitCode(src); break;
    case '<':
      if (curSym.length()) curSym.remove(curSym.length() - 1);
      else if (entered.length()) entered.remove(entered.length() - 1);
      break;
    case 'C': case 'c': clearInput(src); break;
    default: return;
  }
  markDirty();
}

// ===================== DOC CAM BIEN / NUT =====================
void pollKey() {
  uint32_t now = millis();
  bool r = digitalRead(PIN_KEY);
  if (r != key.raw) { key.raw = r; key.changed = now; }
  if (now - key.changed > 25 && r != key.stable) {
    key.stable = r;
    if (r == LOW) { key.downAt = now; key.cleared = false; wake(); }
    else {
      if (!key.cleared) {
        handleSymbol((now - key.downAt) < DOT_MAX_MS ? '.' : '-', "key");
        key.upAt = now; key.letterPending = key.submitPending = true;
      }
    }
  }
  if (key.stable == LOW && !key.cleared && now - key.downAt > CLEAR_HOLD_MS) {
    key.cleared = true; key.letterPending = key.submitPending = false;
    handleSymbol('C', "key");
  }
  if (key.stable == HIGH) {
    if (key.letterPending && now - key.upAt > LETTER_GAP_MS) { key.letterPending = false; handleSymbol('/', "key"); }
    if (key.submitPending && now - key.upAt > SUBMIT_GAP_MS) { key.submitPending = false; handleSymbol('#', "key"); }
  }
}

void pollExit() {
  static bool stable = HIGH, raw = HIGH; static uint32_t changed = 0;
  bool r = digitalRead(PIN_EXIT);
  if (r != raw) { raw = r; changed = millis(); }
  if (millis() - changed > 30 && r != stable) {
    stable = r;
    if (r == LOW) {
      wake();
      if (alarmUntil) { alarmUntil = 0; publishEvent("ALARM_SILENCED", "exit", -1); }
      unlockDoor("exit");                 // luon cho phep thoat tu ben trong
    }
  }
}

void pollDoor() {
  static bool stable = false, raw = false; static uint32_t changed = 0;
  static bool first = true;
  bool r = USE_DOOR_SENSOR && digitalRead(PIN_DOOR) == HIGH;   // HIGH = ho (cua mo)
  uint32_t now = millis();
  if (first) { stable = raw = doorOpen = r; first = false; doorOpenedAt = now; return; }
  if (r != raw) { raw = r; changed = now; }
  if (now - changed > 50 && r != stable) {
    stable = r; doorOpen = r; wake(); markDirty();
    if (doorOpen) {
      doorOpenedAt = now; lastDoorAlarm = 0;
      if (boltLocked) {                     // mo cua khi dang khoa = cay cua
        alarmUntil = now + 10000;
        flashUntil = now + 10000;
        publishEvent("FORCED_OPEN", nullptr, -1);
      } else {
        doorOpenedSinceUnlock = true;
        publishEvent("DOOR_OPEN", nullptr, -1);
      }
    } else {
      doorClosedAt = now;
      publishEvent("DOOR_CLOSED", nullptr, -1);
    }
  }
}

void pollPir() {
  uint32_t now = millis();
  bool r = digitalRead(PIN_PIR) == (PIR_ACTIVE_LOW ? LOW : HIGH);
  if (r) lastPresenceMs = now;
  if (r != irRaw) { irRaw = r; irSince = now; markDirty(); }
  if (!r) { needIrClear = false; return; }
  if (!awake && !needIrClear && now - irSince >= IR_CONFIRM_MS) goAwake("ir");
}

// ===================== LOGIC KHOA =====================
void updateLockLogic() {
  uint32_t now = millis();
  if (!boltLocked) {
    if (doorOpen) {
      if (now - doorOpenedAt > DOOR_ALARM_MS && (lastDoorAlarm == 0 || now - lastDoorAlarm > 30000)) {
        lastDoorAlarm = now; play(P_WARN);
        publishEvent("DOOR_LEFT_OPEN", nullptr, (now - doorOpenedAt) / 1000);
      }
    } else if (doorOpenedSinceUnlock) {
      if (doorClosedAt && now - doorClosedAt > RELOCK_DELAY_MS) lockDoor("auto");
    } else if (now - unlockedAt > UNLOCK_HOLD_MS) {
      lockDoor("auto");
    }
  }
  if (lockoutUntil && !inLockout()) { lockoutUntil = 0; publishEvent("LOCKOUT_END", nullptr, -1); }
  // IR: thuc day ma 30s khong nhap -> ngu; da bat dau nhap -> toi da 60s
  if (awake && boltLocked && !inLockout() && !alarmUntil) {
    if (inputStartMs) {
      if (now - inputStartMs > SESSION_TIMEOUT) { play(P_DENY); goSleep("het 60s nhap"); }
    } else if (now - lastActivity > AWAKE_IDLE_MS) goSleep("30s khong nhap");
  }
  if (!screenOn) { oled.ssd1306_command(SSD1306_DISPLAYON); screenOn = true; }   // OLED luon sang, ke ca luc ngu
}

void updateLeds() {
  uint32_t now = millis();
  bool blinkFast = (now / 150) % 2, blinkSlow = (now / 600) % 2;
  bool red, green = !boltLocked;
  if (now < flashUntil || alarmUntil) red = blinkFast;
  else if (inLockout()) red = blinkSlow;
  else red = boltLocked && (!awayMode || blinkSlow || presence);
  digitalWrite(PIN_LED_R, red);
  digitalWrite(PIN_LED_G, green);
}

// ===================== OLED =====================
void drawOled() {
  static uint32_t last = 0;
  if (!screenOn || millis() - last < 200) return;
  last = millis();
  if (!awake && irRaw && !needIrClear && boltLocked && !inLockout() && !alarmUntil) {   // dang giu tay de thuc day
    uint32_t el = millis() - irSince;
    int32_t l = ((int32_t)IR_CONFIRM_MS - (int32_t)el + 999) / 1000;
    oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE);
    oled.setTextSize(1); oled.setCursor(0, 0); oled.print("AI MORSE LOCK");
    oled.setCursor(0, 18); oled.print("Giu yen truoc cam bien");
    oled.setTextSize(2); oled.setCursor(0, 32); oled.print(l < 0 ? 0 : l); oled.print("s");
    oled.drawRect(0, 54, 128, 10, SSD1306_WHITE);
    oled.fillRect(0, 54, el >= IR_CONFIRM_MS ? 128 : (int)(128UL * el / IR_CONFIRM_MS), 10, SSD1306_WHITE);
    oled.display();
    return;
  }
  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);
  oled.setTextSize(1);
  oled.setCursor(0, 0);
  oled.print("AI MORSE LOCK");
  oled.setCursor(98, 0);
  oled.print(WiFi.status() == WL_CONNECTED ? "W" : "-");
  oled.print(mqtt.connected() ? "M" : "-");
  oled.print(awayMode ? "A" : " ");
  oled.drawLine(0, 9, 127, 9, SSD1306_WHITE);

  oled.setTextSize(2);
  oled.setCursor(0, 13);
  if (inLockout()) { oled.print("WAIT "); oled.print(lockoutRemainS()); oled.print("s"); }
  else if (alarmUntil) oled.print("!ALARM!");
  else oled.print(boltLocked ? "LOCKED" : "OPEN");

  if (!awake && boltLocked && !inLockout() && !alarmUntil) {      // dang ngu: OLED van sang, huong dan thuc day
    oled.setTextSize(1);
    oled.setCursor(0, 33); oled.print("Dang ngu  zZ");
    oled.setCursor(0, 45); oled.print(needIrClear ? "Bo tay ra, dua lai" : "Dua tay truoc IR");
    oled.setCursor(0, 55); oled.print("giu 5s de nhap ma");
    oled.display();
    return;
  }
  oled.setTextSize(1);
  oled.setCursor(0, 33);
  oled.print("Ma : "); oled.print(shownInput());
  if (curSym.length()) { oled.print("["); oled.print(curSym); oled.print("]"); }
  oled.setCursor(0, 43);
  if (!boltLocked && !doorOpenedSinceUnlock) {
    int32_t left = (int32_t)(UNLOCK_HOLD_MS - (millis() - unlockedAt)) / 1000 + 1;
    oled.print("Tu khoa sau "); oled.print(left < 0 ? 0 : left); oled.print("s");
  } else {
    oled.print("Sai: "); oled.print(fails); oled.print("/"); oled.print(MAX_FAILS);
    oled.print("  "); oled.print(lastEvent.substring(0, 10));
  }
  oled.setCursor(0, 55);
  uint32_t nowD = millis();
  if (awake && boltLocked && !inLockout()) {
    if (inputStartMs) { int32_t l = ((int32_t)SESSION_TIMEOUT - (int32_t)(nowD - inputStartMs)) / 1000; oled.print("Con "); oled.print(l < 0 ? 0 : l); oled.print("s nhap"); }
    else { int32_t l = ((int32_t)AWAKE_IDLE_MS - (int32_t)(nowD - lastActivity)) / 1000; oled.print("Ngu sau "); oled.print(l < 0 ? 0 : l); oled.print("s"); }
  } else { oled.print("Cua:"); oled.print(doorOpen ? "MO " : "DONG"); }
  oled.print(" IR:"); oled.print(irRaw ? "CO" : "--");
  if (inputStartMs) {                          // thanh thoi gian phien nhap 60s
    uint32_t el = nowD - inputStartMs;
    int w = el >= SESSION_TIMEOUT ? 0 : (int)(128 - 128UL * el / SESSION_TIMEOUT);
    oled.drawFastHLine(0, 63, w, SSD1306_WHITE);
  }
  oled.display();
}

// ===================== MQTT =====================
void handleCommand(JsonDocument& d) {
  const char* cmd = d["cmd"] | "";
  const char* tok = d["token"] | "";
  const char* by  = d["by"]  | "remote";
  if (!strcmp(cmd, "status") || !strcmp(cmd, "ping")) { publishState(true); return; }
  if (strcmp(tok, CMD_TOKEN) != 0) { publishEvent("AUTH_FAIL", by, -1); play(P_DENY); return; }
  wake();
  if      (!strcmp(cmd, "unlock")) unlockDoor(by);
  else if (!strcmp(cmd, "lock"))   lockDoor(by);
  else if (!strcmp(cmd, "reset"))  resetLockout(by);
  else if (!strcmp(cmd, "silence")) { alarmUntil = 0; flashUntil = 0; publishEvent("ALARM_SILENCED", by, -1); }
  else if (!strcmp(cmd, "mute"))   { muted = d["on"] | !muted; markDirty(); }
  else if (!strcmp(cmd, "away"))   { awayMode = d["on"] | !awayMode; publishEvent(awayMode ? "AWAY_ON" : "AWAY_OFF", by, -1); }
  else if (!strcmp(cmd, "setcode")) {
    if (!setCode(String((const char*)(d["code"] | "")), by)) publishEvent("CODE_INVALID", by, -1);
  }
  else publishEvent("UNKNOWN_CMD", by, -1);
  markDirty();
}

void onMqtt(char* topic, byte* payload, unsigned int len) {
  if (!strcmp(topic, T_SYM)) {
    if (!REQUIRE_PRESENCE) goAwake("gesture");
    if (REQUIRE_PRESENCE && !awake) {          // dang ngu -> phai dung truoc IR 5s moi nhan cu chi
      if (lastNoPresenceEvt == 0 || millis() - lastNoPresenceEvt > 10000) {   // chong spam
        lastNoPresenceEvt = millis();
        publishEvent("SYM_NO_PRESENCE", "gesture", -1);
      }
      Serial.println("[IR] bo qua ky hieu: dang ngu (dung truoc IR 5s de thuc day)");
      return;
    }
    char tmp[64];                                // copy: publish trong callback ghi de buffer
    unsigned int n = len < sizeof(tmp) - 1 ? len : sizeof(tmp) - 1;
    memcpy(tmp, payload, n); tmp[n] = 0;
    for (unsigned int i = 0; i < n; i++) handleSymbol(tmp[i], "gesture");
    return;
  }
  if (!strcmp(topic, T_CMD)) {
    JsonDocument d;
    DeserializationError e = deserializeJson(d, payload, len);
    if (e) { Serial.printf("[MQTT] JSON loi: %s\n", e.c_str()); return; }
    handleCommand(d);
  }
}

void ensureWifi() {
  static uint32_t lastTry = 0;
  static bool wasUp = false;
  bool up = WiFi.status() == WL_CONNECTED;
  if (up && !wasUp) { Serial.print("[WIFI] OK IP="); Serial.println(WiFi.localIP()); markDirty(); }
  wasUp = up;
  if (up) return;
  if (lastTry == 0 || millis() - lastTry > 15000) {
    lastTry = millis();
    Serial.println("[WIFI] dang ket noi...");
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASS, WIFI_CHANNEL);
  }
}

void ensureMqtt() {
  static uint32_t lastTry = 0;
  if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
  if (lastTry && millis() - lastTry < 3000) return;
  lastTry = millis();
  char cid[32];
  snprintf(cid, sizeof(cid), "n01lock-%08lx", (unsigned long)esp_random());
  Serial.printf("[MQTT] ket noi %s ...\n", MQTT_HOST);
  if (mqtt.connect(cid, nullptr, nullptr, T_STATUS, 1, true, "offline")) {
    Serial.println("[MQTT] OK");
    mqtt.publish(T_STATUS, "online", true);
    mqtt.subscribe(T_CMD, 1);
    mqtt.subscribe(T_SYM, 1);
    if (!bootEventSent) { bootEventSent = true; publishEvent("BOOT", nullptr, -1); }
    publishState(true);
  } else {
    Serial.printf("[MQTT] loi rc=%d\n", mqtt.state());
  }
}

// ===================== SERIAL =====================
void printHelp() {
  Serial.println(F("--- AI MORSE LOCK ---"));
  Serial.println(F("Go ky hieu: . - / (het chu) # (gui) < (xoa 1) C (xoa het). VD: ... --- ...#"));
  Serial.println(F("Lenh: unlock | lock | status | reset | away | silence | setcode ABC | goc 45 | help"));
  Serial.println(F("Nut xanh duong = phim Morse (nhan ngan=., dai=-; nha 1s=het chu, 2.5s=gui)"));
}

void printStatus() {
  Serial.printf("lock=%s door=%s pir=%d away=%d input=%s[%s] fails=%u lockout=%lus wifi=%d mqtt=%d\n",
    boltLocked ? "LOCKED" : "UNLOCKED", doorOpen ? "OPEN" : "CLOSED", presence, awayMode,
    shownInput().c_str(), curSym.c_str(), fails, (unsigned long)lockoutRemainS(),
    WiFi.status() == WL_CONNECTED, mqtt.connected());
}

void processLine(String s) {
  s.trim();
  if (!s.length()) return;
  String low = s; low.toLowerCase();
  if      (low == "unlock")  unlockDoor("serial");
  else if (low == "lock")    lockDoor("serial");
  else if (low == "status")  { printStatus(); publishState(true); }
  else if (low == "reset")   resetLockout("serial");
  else if (low == "away")    { awayMode = !awayMode; publishEvent(awayMode ? "AWAY_ON" : "AWAY_OFF", "serial", -1); }
  else if (low == "silence") { alarmUntil = 0; flashUntil = 0; }
#if SERVO_360
  else if (low.startsWith("spin ")) {            // do thoi gian quay 1 vong, vd: spin 900
    long ms = low.substring(5).toInt();
    if (ms > 0 && ms <= 10000) servoSpin((uint32_t)ms, SERVO_SPEED);
  }
#else
  else if (low.startsWith("goc ")) {             // thu goc servo 180, vd: goc 45
    int a = (int)low.substring(4).toInt();
    if (a < 0) a = 0; if (a > 180) a = 180;
    bolt.write(a);
    Serial.printf("[SERVO] goc %d\n", a);
  }
#endif
  else if (low == "help")    printHelp();
  else if (low.startsWith("setcode ")) {
    Serial.println(setCode(s.substring(8), "serial") ? "[CODE] da doi ma" : "[CODE] ma khong hop le (A-Z0-9, 1-8 ky tu)");
  }
  else for (size_t i = 0; i < s.length(); i++) handleSymbol(s[i], "serial");
}

void pollSerial() {
  static String line;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') { processLine(line); line = ""; }
    else if (line.length() < 64) line += c;
  }
}

// ===================== SETUP / LOOP =====================
void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELAY, OUTPUT);
  digitalWrite(PIN_RELAY, RELAY_ACTIVE_LOW);   // relay tat luc khoi dong
  pinMode(PIN_LED_G, OUTPUT);
  pinMode(PIN_LED_R, OUTPUT);
  pinMode(PIN_PIR, INPUT);
  pinMode(PIN_KEY, INPUT_PULLUP);
  pinMode(PIN_EXIT, INPUT_PULLUP);
  pinMode(PIN_DOOR, INPUT_PULLUP);

  ESP32PWM::allocateTimer(0);                  // servo dung timer 0, buzzer timer 3
  bolt.setPeriodHertz(50);
  bolt.attach(PIN_SERVO, 500, 2400);
#if SERVO_360
  bolt.detach();                               // servo 360: khong phat xung = dung yen
#endif
  buzzInit();

  prefs.begin("morselock", false);
  secretCode = prefs.getString("code", DEFAULT_CODE);

  Wire.begin(21, 22);                          // SDA = D21, SCL = D22
  uint8_t found = 0;
  for (uint8_t a = 1; a < 127; a++) {          // quet I2C de kiem tra day OLED
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) { Serial.printf("[I2C] thay thiet bi o dia chi 0x%02X\n", a); if (!found) found = a; }
  }
  if (!found) Serial.println("[I2C] KHONG thay thiet bi nao -> kiem tra VCC/GND/SDA(D21)/SCL(D22) cua OLED");
  uint8_t addr = (found == 0x3D) ? 0x3D : 0x3C;
  if (!oled.begin(SSD1306_SWITCHCAPVCC, addr)) Serial.println("[OLED] khong khoi tao duoc");
  else Serial.printf("[OLED] OK o dia chi 0x%02X\n", addr);
  oled.clearDisplay(); oled.display();

  setBolt(true);
  pollDoor();
  WiFi.mode(WIFI_STA);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqtt);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(30);
  mqtt.setSocketTimeout(15);                      // mang 4G/hotspot cham -> cho CONNACK lau hon
  lastActivity = millis();
  printHelp();
  Serial.printf("[CODE] do dai ma hien tai: %u ky tu\n", (unsigned)secretCode.length());
  play(P_LOCK);
}

void updateServo() {
#if SERVO_360
  uint32_t now = millis();
  if (servoStopAt && (int32_t)(now - servoStopAt) >= 0) {
    servoStopAt = 0;
    bolt.writeMicroseconds(1500 + SERVO_TRIM * 10);   // xung trung tinh 1500 us = phanh chu dong
    servoDetachAt = now + SERVO_BRAKE_MS;
  }
  if (servoDetachAt && (int32_t)(now - servoDetachAt) >= 0) {
    servoDetachAt = 0;
    bolt.detach();                             // ngat xung -> dung han, khong troi
  }
#endif
}

void loop() {
  updateServo();
  ensureWifi();
  ensureMqtt();
  mqtt.loop();
  pollKey();
  pollExit();
  pollDoor();
  pollPir();
  pollSerial();
  updateLockLogic();
  updateBuzzer();
  updateLeds();
  drawOled();
  publishState(false);
  delay(5);
}
