# Matrikontho ESP32 risk LED indicator

The ESP32 polls the Matrikontho FastAPI backend every 3 seconds. When a screening is assessed, the backend publishes only the risk category (no name, transcript, symptoms, or other patient details) to a small in-memory device state.

| Assessment | LED |
|---|---|
| HIGH | Red |
| MODERATE | Yellow |
| LOW | Green |
| Unknown, network/API error, or not yet assessed | Yellow |

## 1. Wiring (ESP32 DevKit V1)

Use three individual LEDs and three 220–330 Ω resistors. All LED cathodes share ESP32 GND.

| ESP32 | Connect to |
|---|---|
| GPIO 25 | 220–330 Ω resistor → red LED anode (+, long leg) |
| GPIO 26 | 220–330 Ω resistor → yellow LED anode (+, long leg) |
| GPIO 27 | 220–330 Ω resistor → green LED anode (+, long leg) |
| GND | Each LED cathode (−, short leg/flat side) |

Do not connect an LED directly to a GPIO without a current-limiting resistor. Use a common ground. GPIO 25/26/27 are used by this sketch; check your particular ESP32 board pin labels.

## 2. Backend setup

In `redesign/backend/.env` (or your Railway service variables), set a long random secret:

```env
ESP32_DEVICE_TOKEN=use-a-long-random-secret-here
```

Keep this value private. Do not put it in frontend code or commit your real `.env`. Deploy/restart the backend after setting it. The device endpoint is `GET /device/risk` and requires the `X-Device-Token` header.

This prototype keeps the latest risk in process memory. It resets to MODERATE on restart and may not synchronize across multiple backend instances. For a multi-instance/production setup, replace the in-memory state with a shared database/Redis device-state record.

## 3. Arduino IDE setup

1. Install Arduino IDE and add ESP32 board support (Espressif Systems).
2. Select your board (e.g. `ESP32 Dev Module`) and its COM port.
3. Install the **ArduinoJson** library (Benoit Blanchon) from Library Manager. `WiFi`, `HTTPClient`, and `WiFiClientSecure` are included with the ESP32 board package.
4. Open `esp32_risk_led.ino`. Fill in `WIFI_SSID`, `WIFI_PASSWORD`, `API_URL`, and `DEVICE_TOKEN`. Use the deployed HTTPS backend URL, not the frontend URL.
5. Upload, then open Serial Monitor at 115200 baud.

`client.setInsecure()` is used here to simplify a demo with HTTPS. It does not verify the server certificate and is not suitable for production; install the backend's trusted root CA with `setCACert()` before deployment.

## 4. Test sequence

1. Power the ESP32 and confirm yellow appears initially.
2. Complete a Matrikontho screening and press the final assess/see-result action.
3. Within about 3 seconds, the LED should change to the reported risk colour.
4. Check Serial Monitor for the returned risk category or HTTP errors.

The ESP32 does not itself calculate medical risk. It displays the category returned by Matrikontho's existing triage engine. It is a supplementary indicator only—not a medical alarm or substitute for clinical assessment. Do not use it as the sole basis for care decisions.
