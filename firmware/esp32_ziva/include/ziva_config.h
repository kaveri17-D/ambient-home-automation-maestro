#pragma once

// Ziva ESP32 / ESP8266 Firmware Configuration
#define ZIVA_FIRMWARE_VERSION "1.0.0"

// Wi-Fi Provisioning (replace or provision via serial/captive portal before flashing)
#ifndef ZIVA_WIFI_SSID
#define ZIVA_WIFI_SSID "YOUR_WIFI_SSID"
#endif
#ifndef ZIVA_WIFI_PASSWORD
#define ZIVA_WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#endif

// MQTT Broker Configuration
#ifndef ZIVA_MQTT_HOST
#define ZIVA_MQTT_HOST "192.168.1.10"
#endif
#ifndef ZIVA_MQTT_PORT
#define ZIVA_MQTT_PORT 1883
#endif
#ifndef ZIVA_MQTT_USER
#define ZIVA_MQTT_USER ""
#endif
#ifndef ZIVA_MQTT_PASS
#define ZIVA_MQTT_PASS ""
#endif
#ifndef ZIVA_TOPIC_PREFIX
#define ZIVA_TOPIC_PREFIX "ambient"
#endif

// Device Identity
#ifndef ZIVA_DEVICE_ID
#define ZIVA_DEVICE_ID "esp32-ziva-node-01"
#endif
#ifndef ZIVA_DEVICE_NAME
#define ZIVA_DEVICE_NAME "Ziva Smart Node"
#endif
#ifndef ZIVA_DEVICE_TYPE
#define ZIVA_DEVICE_TYPE "light"
#endif

// Safe GPIO Handling: relays MUST boot OFF unless explicitly overridden
// NOTE: Low-voltage prototype only — never connect directly to AC mains without certified isolation/relay modules.
#ifndef ZIVA_RELAY_PIN
#define ZIVA_RELAY_PIN 2
#endif
#ifndef ZIVA_PWM_PIN
#define ZIVA_PWM_PIN 4
#endif
#ifndef ZIVA_SENSOR_PIN
#define ZIVA_SENSOR_PIN 14
#endif
#define ZIVA_RELAY_DEFAULT_STATE LOW
#define ZIVA_HEARTBEAT_INTERVAL_MS 15000
