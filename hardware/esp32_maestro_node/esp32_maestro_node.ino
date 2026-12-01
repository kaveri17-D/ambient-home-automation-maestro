/*
 * Ambient Home Automation Maestro — ESP32 MQTT Node Firmware
 * Hardware: ESP32 DevKit v1 + DHT22 + LDR + PIR + Relay
 * Broker: Eclipse Mosquitto (TCP 1883)
 */

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <DHT.h>

// Replace at compile time or load from NVS Preferences (never commit real secrets)
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* MQTT_BROKER = "192.168.1.100";
const int MQTT_PORT = 1883;

const char* DEVICE_HARDWARE_ID = "esp32-living-light";
const char* TEMP_SENSOR_ID = "esp32-living-temp";
const char* LUX_SENSOR_ID = "esp32-living-lux";
const char* MOTION_SENSOR_ID = "esp32-living-motion";

#define DHT_PIN 4
#define DHT_TYPE DHT22
#define LDR_PIN 34
#define PIR_PIN 27
#define RELAY_PIN 26

WiFiClient espClient;
PubSubClient mqtt(espClient);
DHT dht(DHT_PIN, DHT_TYPE);

unsigned long lastTelemetryMs = 0;
const unsigned long TELEMETRY_INTERVAL_MS = 5000;
bool relayState = false;

String commandTopic() {
  return String("ambient/devices/") + DEVICE_HARDWARE_ID + "/command";
}

String stateTopic() {
  return String("ambient/devices/") + DEVICE_HARDWARE_ID + "/state";
}

String statusTopic() {
  return String("ambient/devices/") + DEVICE_HARDWARE_ID + "/status";
}

void publishDeviceState() {
  StaticJsonDocument<192> doc;
  doc["is_on"] = relayState;
  char buf[192];
  serializeJson(doc, buf);
  mqtt.publish(stateTopic().c_str(), buf, true);
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  StaticJsonDocument<256> doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) return;

  if (doc.containsKey("is_on")) {
    relayState = doc["is_on"].as<bool>();
    digitalWrite(RELAY_PIN, relayState ? HIGH : LOW);
    publishDeviceState();
  }
}

void ensureMqttConnected() {
  while (!mqtt.connected()) {
    String clientId = String("maestro-") + DEVICE_HARDWARE_ID;
    if (mqtt.connect(clientId.c_str(), statusTopic().c_str(), 1, true, "offline")) {
      mqtt.publish(statusTopic().c_str(), "online", true);
      mqtt.subscribe(commandTopic().c_str());
      publishDeviceState();
    } else {
      delay(3000);
    }
  }
}

void publishTelemetry(const char* sensorId, float value) {
  StaticJsonDocument<128> doc;
  doc["value"] = value;
  char buf[128];
  serializeJson(doc, buf);
  String topic = String("ambient/sensors/") + sensorId + "/telemetry";
  mqtt.publish(topic.c_str(), buf);
}

void setup() {
  Serial.begin(115200);
  pinMode(RELAY_PIN, OUTPUT);
  pinMode(PIR_PIN, INPUT);
  digitalWrite(RELAY_PIN, LOW);
  dht.begin();

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
  }

  mqtt.setServer(MQTT_BROKER, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
}

void loop() {
  if (!mqtt.connected()) {
    ensureMqttConnected();
  }
  mqtt.loop();

  unsigned long now = millis();
  if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    float tempC = dht.readTemperature();
    if (!isnan(tempC)) {
      publishTelemetry(TEMP_SENSOR_ID, tempC);
    }
    int rawLdr = analogRead(LDR_PIN);
    float lux = map(rawLdr, 0, 4095, 0, 1000);
    publishTelemetry(LUX_SENSOR_ID, lux);
    int motion = digitalRead(PIR_PIN);
    publishTelemetry(MOTION_SENSOR_ID, motion ? 1.0 : 0.0);
  }
}
