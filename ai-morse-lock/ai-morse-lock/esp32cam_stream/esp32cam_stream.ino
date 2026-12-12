/*
 * ESP32-CAM (AI-Thinker) - Tang Sensing that: stream MJPEG cho morse_ai.py
 *   http://<IP>:81/stream    -> python morse_ai.py --src http://<IP>:81/stream --no-flip
 *   http://<IP>/capture      -> 1 anh JPEG          (cong 80, dung duoc khi dang stream)
 *   http://<IP>/led?v=0..255 -> den flash tro sang (AI tu goi khi thieu sang)
 *   http://<IP>/status       -> trang thai JSON
 * Arduino IDE: Board "AI Thinker ESP32-CAM", PSRAM Enabled. Nap qua de ESP32-CAM-MB.
 */
#include "esp_camera.h"
#include "esp_http_server.h"
#include <WiFi.h>
#if __has_include(<esp_arduino_version.h>)
#include <esp_arduino_version.h>
#endif
#ifndef ESP_ARDUINO_VERSION_MAJOR
#define ESP_ARDUINO_VERSION_MAJOR 2
#endif

#if __has_include("secrets.h")
#include "secrets.h"     // WIFI_SSID, WIFI_PASS that - file rieng, KHONG push len GitHub
#else
#define WIFI_SSID "TEN_WIFI_2.4GHz"   // cung mang voi laptop chay morse_ai.py (hoac tao secrets.h)
#define WIFI_PASS "MAT_KHAU_WIFI"
#endif
#define FLASH_LED 4
#define FLASH_CH 7          // kenh LEDC rieng (timer 3), camera dung kenh 0 / timer 0
#define FLASH_MAX 200       // gioi han do sang LED (LED flash rat nong neu bat 100% lau)
int flashDuty = 0;

void flashInit() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(FLASH_LED, 5000, 8, FLASH_CH);
#else
  ledcSetup(FLASH_CH, 5000, 8);
  ledcAttachPin(FLASH_LED, FLASH_CH);
#endif
}
void setFlash(int v) {
  v = constrain(v, 0, FLASH_MAX);
  flashDuty = v;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(FLASH_LED, v);
#else
  ledcWrite(FLASH_CH, v);
#endif
}

// AI-Thinker pinout
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

#define BOUNDARY "n01morseframe"
static const char* STREAM_TYPE = "multipart/x-mixed-replace;boundary=" BOUNDARY;
static const char* STREAM_SEP = "\r\n--" BOUNDARY "\r\n";
static const char* STREAM_PART = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";
httpd_handle_t server = NULL, ctrl = NULL;

static esp_err_t stream_handler(httpd_req_t* req) {
  char part[64];
  esp_err_t res = httpd_resp_set_type(req, STREAM_TYPE);
  if (res != ESP_OK) return res;
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  while (true) {
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) { Serial.println("fb loi"); return ESP_FAIL; }
    size_t hlen = snprintf(part, sizeof(part), STREAM_PART, (unsigned)fb->len);
    res = httpd_resp_send_chunk(req, STREAM_SEP, strlen(STREAM_SEP));
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, part, hlen);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    esp_camera_fb_return(fb);
    if (res != ESP_OK) break;          // client ngat ket noi
  }
  return res;
}

static esp_err_t capture_handler(httpd_req_t* req) {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) { httpd_resp_send_500(req); return ESP_FAIL; }
  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  esp_err_t res = httpd_resp_send(req, (const char*)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

static esp_err_t led_handler(httpd_req_t* req) {
  char q[32], v[8];
  int val = -1;
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) == ESP_OK && httpd_query_key_value(q, "v", v, sizeof(v)) == ESP_OK)
    val = atoi(v);
  if (val < 0 || val > 255) { httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "dung /led?v=0..255"); return ESP_FAIL; }
  setFlash(val);
  char out[40];
  snprintf(out, sizeof(out), "{\"led\":%d}", flashDuty);
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, out, strlen(out));
}

static esp_err_t status_handler(httpd_req_t* req) {
  char out[96];
  snprintf(out, sizeof(out), "{\"led\":%d,\"rssi\":%d,\"heap\":%u}", flashDuty, WiFi.RSSI(), (unsigned)ESP.getFreeHeap());
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, out, strlen(out));
}

void startServer() {
  // cong 80: dieu khien (chay rieng nen van tra loi khi cong 81 dang stream)
  httpd_config_t c80 = HTTPD_DEFAULT_CONFIG();
  httpd_uri_t c = {"/capture", HTTP_GET, capture_handler, NULL};
  httpd_uri_t l = {"/led", HTTP_GET, led_handler, NULL};
  httpd_uri_t st = {"/status", HTTP_GET, status_handler, NULL};
  if (httpd_start(&ctrl, &c80) == ESP_OK) {
    httpd_register_uri_handler(ctrl, &c);
    httpd_register_uri_handler(ctrl, &l);
    httpd_register_uri_handler(ctrl, &st);
  }
  // cong 81: stream
  httpd_config_t c81 = HTTPD_DEFAULT_CONFIG();
  c81.server_port = 81;
  c81.ctrl_port += 1;
  httpd_uri_t s = {"/stream", HTTP_GET, stream_handler, NULL};
  if (httpd_start(&server, &c81) == ESP_OK) httpd_register_uri_handler(server, &s);
}

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  while (true) {
    Serial.printf("WiFi -> \"%s\" ", WIFI_SSID);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    uint32_t t0 = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - t0 < 20000) { delay(500); Serial.print("."); }
    if (WiFi.status() == WL_CONNECTED) { Serial.printf(" OK  RSSI=%d dBm\n", WiFi.RSSI()); return; }
    int st = WiFi.status();
    Serial.printf("\nKhong ket noi duoc (status=%d: %s)\n", st,
      st == WL_NO_SSID_AVAIL ? "KHONG THAY MANG - hotspot tat/5GHz/qua xa" :
      st == WL_CONNECT_FAILED ? "SAI MAT KHAU" : "het thoi gian");
    WiFi.disconnect();
    delay(200);
    Serial.println("Cac mang ESP32-CAM nhin thay:");
    int n = WiFi.scanNetworks();
    for (int i = 0; i < n; i++) Serial.printf("  %-28s %4d dBm  ch%d\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i), WiFi.channel(i));
    if (n <= 0) Serial.println("  (khong thay mang nao - kiem tra anten)");
    delay(2000);
  }
}

void setup() {
  Serial.begin(115200);
  flashInit();
  setFlash(0);
  connectWifi();                        // Wi-Fi TRUOC camera: tranh nhieu XCLK + FB-OVF luc cho
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM; c.pin_d1 = Y3_GPIO_NUM; c.pin_d2 = Y4_GPIO_NUM; c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM; c.pin_d5 = Y7_GPIO_NUM; c.pin_d6 = Y8_GPIO_NUM; c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM; c.pin_pclk = PCLK_GPIO_NUM; c.pin_vsync = VSYNC_GPIO_NUM; c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM; c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 10000000;           // 10MHz: it nhieu Wi-Fi, het FB-OVF
  c.pixel_format = PIXFORMAT_JPEG;
  c.grab_mode = CAMERA_GRAB_LATEST;     // luon lay khung moi nhat -> giam tre
  if (psramFound()) { c.frame_size = FRAMESIZE_VGA; c.jpeg_quality = 12; c.fb_count = 2; c.fb_location = CAMERA_FB_IN_PSRAM; }
  else              { c.frame_size = FRAMESIZE_QVGA; c.jpeg_quality = 15; c.fb_count = 1; c.fb_location = CAMERA_FB_IN_DRAM; }
  if (esp_camera_init(&c) != ESP_OK) { Serial.println("Camera init loi -> khoi dong lai"); delay(2000); ESP.restart(); }
  sensor_t* s = esp_camera_sensor_get();
  // toi uu cho thieu sang: tu dong phoi sang + tang ich, them bu sang
  s->set_gain_ctrl(s, 1);
  s->set_exposure_ctrl(s, 1);
  s->set_aec2(s, 1);
  s->set_ae_level(s, 1);
  s->set_gainceiling(s, GAINCEILING_32X);
  s->set_brightness(s, 1);
  s->set_bpc(s, 1);
  s->set_wpc(s, 1);
  s->set_lenc(s, 1);
  s->set_vflip(s, 0);                   // anh bi lon nguoc -> doi thanh 1
  s->set_hmirror(s, 1);                 // lat guong de thao tac tay tu nhien (AI chay --no-flip)

  startServer();
  Serial.printf("Stream: http://%s:81/stream\n", WiFi.localIP().toString().c_str());
  Serial.printf("Den:    http://%s/led?v=100\n", WiFi.localIP().toString().c_str());
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) { WiFi.reconnect(); delay(3000); }
  delay(1000);
}
