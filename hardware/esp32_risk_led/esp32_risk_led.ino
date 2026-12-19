/* Matrikontho ESP32 risk indicator
 * Polls GET /device/risk and lights one LED:
 * HIGH=red, MODERATE=yellow, LOW=green.
 * Unknown/stale/API error = yellow (cautious fallback).
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <ArduinoJson.h>

const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
// Use the HTTPS URL of the deployed FastAPI backend, e.g. https://your-api.up.railway.app
const char* API_URL = "https://YOUR_BACKEND_DOMAIN/device/risk";
const char* DEVICE_TOKEN = "PASTE_THE_SAME_ESP32_DEVICE_TOKEN_HERE";

// ESP32 DevKit V1 safe general-purpose GPIOs
const int RED_PIN = 25;
const int YELLOW_PIN = 26;
const int GREEN_PIN = 27;
const unsigned long POLL_INTERVAL_MS = 3000;
unsigned long lastPoll = 0;

void setLeds(bool red, bool yellow, bool green) {
  digitalWrite(RED_PIN, red ? HIGH : LOW);
  digitalWrite(YELLOW_PIN, yellow ? HIGH : LOW);
  digitalWrite(GREEN_PIN, green ? HIGH : LOW);
}

void setRisk(String level) {
  level.toUpperCase();
  if (level == "HIGH") setLeds(true, false, false);
  else if (level == "LOW") setLeds(false, false, true);
  else setLeds(false, true, false); // MODERATE / UNKNOWN => yellow
  Serial.println("Risk indicator: " + level);
}

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to Wi-Fi");
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 20000) {
    delay(500); Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("Connected. IP: "); Serial.println(WiFi.localIP());
  } else {
    Serial.println("Wi-Fi connection failed; retrying later.");
  }
}

void fetchRisk() {
  if (WiFi.status() != WL_CONNECTED) {
    setRisk("UNKNOWN");
    connectWiFi();
    return;
  }

  WiFiClientSecure client;
  // For a quick prototype only. Production deployments should install the
  // backend CA certificate and use client.setCACert(root_ca).
  client.setInsecure();
  HTTPClient http;
  http.setTimeout(5000);
  if (!http.begin(client, API_URL)) {
    setRisk("UNKNOWN"); return;
  }
  http.addHeader("X-Device-Token", DEVICE_TOKEN);
  int code = http.GET();
  if (code == HTTP_CODE_OK) {
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, http.getString());
    if (!err) {
      String level = doc["risk_level"] | "MODERATE";
      setRisk(level);
    } else setRisk("UNKNOWN");
  } else {
    Serial.printf("API HTTP error: %d\n", code);
    setRisk("UNKNOWN");
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  pinMode(RED_PIN, OUTPUT); pinMode(YELLOW_PIN, OUTPUT); pinMode(GREEN_PIN, OUTPUT);
  setRisk("MODERATE"); // safe initial state until API is reached
  connectWiFi();
  fetchRisk();
}

void loop() {
  if (millis() - lastPoll >= POLL_INTERVAL_MS) {
    lastPoll = millis();
    fetchRisk();
  }
  delay(20);
}
