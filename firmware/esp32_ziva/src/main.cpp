#include <Arduino.h>
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <ArduinoOTA.h>

#if defined(ESP32)
  #include <WiFi.h>
  #include <WiFiClientSecure.h>
  #include <esp_task_wdt.h>
#elif defined(ESP8266)
  #include <ESP8266WiFi.h>
  #include <WiFiClientSecure.h>
#endif

#include "ziva_config.h"

#ifdef ZIVA_MQTT_TLS
WiFiClientSecure wifiClient;
#else
WiFiClient wifiClient;
#endif
PubSubClient mqtt(wifiClient);

static bool g_relay_on = false;
static int g_brightness = 100;
static int g_fan_speed = 1;
static unsigned long g_last_heartbeat = 0;

String topic_for(const char* channel) {
  return String(ZIVA_TOPIC_PREFIX) + "/devices/" + ZIVA_DEVICE_ID + "/" + channel;
}

void publish_state() {
  JsonDocument doc;
  doc["is_on"] = g_relay_on;
  doc["brightness"] = g_brightness;
  doc["speed"] = g_fan_speed;
  doc["firmware_version"] = ZIVA_FIRMWARE_VERSION;
  doc["rssi"] = WiFi.RSSI();
  String out;
  serializeJson(doc, out);
  mqtt.publish(topic_for("state").c_str(), out.c_str(), true);
}

void publish_ack(const char* command_id, bool ok, const char* err = nullptr) {
  JsonDocument doc;
  doc["command_id"] = command_id;
  doc["ok"] = ok;
  if (err != nullptr) doc["error"] = err;
  JsonObject st = doc["state"].to<JsonObject>();
  st["is_on"] = g_relay_on;
  st["brightness"] = g_brightness;
  st["speed"] = g_fan_speed;
  String out;
  serializeJson(doc, out);
  mqtt.publish(topic_for("ack").c_str(), out.c_str(), false);
}

void publish_discovery() {
  JsonDocument doc;
  doc["hardware_id"] = ZIVA_DEVICE_ID;
  doc["name"] = ZIVA_DEVICE_NAME;
  doc["device_type"] = ZIVA_DEVICE_TYPE;
  doc["manufacturer"] = "Espressif / Ziva";
  doc["firmware_version"] = ZIVA_FIRMWARE_VERSION;
  String disc_topic = String(ZIVA_TOPIC_PREFIX) + "/discovery/" + ZIVA_DEVICE_ID;
  String out;
  serializeJson(doc, out);
  mqtt.publish(disc_topic.c_str(), out.c_str(), true);
}

void on_mqtt_message(char* topic, byte* payload, unsigned int length) {
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) return;

  const char* command_id = doc["command_id"] | "";
  const char* action = doc["action"] | "";

  if (strcmp(action, "turn_on") == 0) {
    g_relay_on = true;
    digitalWrite(ZIVA_RELAY_PIN, HIGH);
    publish_state();
    publish_ack(command_id, true);
  } else if (strcmp(action, "turn_off") == 0) {
    g_relay_on = false;
    digitalWrite(ZIVA_RELAY_PIN, LOW);
    publish_state();
    publish_ack(command_id, true);
  } else if (strcmp(action, "set_brightness") == 0) {
    g_brightness = constrain((int)(doc["params"]["brightness"] | 100), 0, 100);
    g_relay_on = g_brightness > 0;
    digitalWrite(ZIVA_RELAY_PIN, g_relay_on ? HIGH : LOW);
    analogWrite(ZIVA_PWM_PIN, map(g_brightness, 0, 100, 0, 255));
    publish_state();
    publish_ack(command_id, true);
  } else if (strcmp(action, "set_speed") == 0) {
    g_fan_speed = constrain((int)(doc["params"]["speed"] | 1), 0, 3);
    g_relay_on = g_fan_speed > 0;
    digitalWrite(ZIVA_RELAY_PIN, g_relay_on ? HIGH : LOW);
    publish_state();
    publish_ack(command_id, true);
  } else {
    publish_ack(command_id, false, "unsupported_action");
  }
}

void connect_wifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(ZIVA_WIFI_SSID, ZIVA_WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
  }
}

void connect_mqtt() {
  if (mqtt.connected()) return;
  String lwt_topic = topic_for("status");
  const char* lwt_payload = "{\"status\":\"offline\"}";
  bool ok = strlen(ZIVA_MQTT_USER) > 0
    ? mqtt.connect(ZIVA_DEVICE_ID, ZIVA_MQTT_USER, ZIVA_MQTT_PASS, lwt_topic.c_str(), 1, true, lwt_payload)
    : mqtt.connect(ZIVA_DEVICE_ID, lwt_topic.c_str(), 1, true, lwt_payload);
  if (ok) {
    mqtt.publish(lwt_topic.c_str(), "{\"status\":\"online\"}", true);
    mqtt.subscribe(topic_for("command").c_str(), 1);
    publish_discovery();
    publish_state();
  }
}

void setup() {
  Serial.begin(115200);
  // Safe GPIO initialization: relay stays OFF at boot
  pinMode(ZIVA_RELAY_PIN, OUTPUT);
  digitalWrite(ZIVA_RELAY_PIN, ZIVA_RELAY_DEFAULT_STATE);
  pinMode(ZIVA_PWM_PIN, OUTPUT);
  pinMode(ZIVA_SENSOR_PIN, INPUT);

  connect_wifi();
  #if defined(ESP32)
  esp_task_wdt_init(15, true);
  esp_task_wdt_add(NULL);
  #endif
  ArduinoOTA.setHostname(ZIVA_DEVICE_ID);
  ArduinoOTA.begin();

  mqtt.setServer(ZIVA_MQTT_HOST, ZIVA_MQTT_PORT);
  mqtt.setCallback(on_mqtt_message);
  connect_mqtt();
}

void loop() {
  connect_wifi();
  if (!mqtt.connected()) {
    connect_mqtt();
    delay(1000);
  }
  mqtt.loop();
  ArduinoOTA.handle();
  #if defined(ESP32)
  esp_task_wdt_reset();
  #endif

  unsigned long now = millis();
  if (now - g_last_heartbeat >= ZIVA_HEARTBEAT_INTERVAL_MS) {
    g_last_heartbeat = now;
    publish_state();
  }
}
