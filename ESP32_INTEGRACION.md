# Guía de Integración HTTP para Sensores (ESP32)

El backend FastAPI recibe **datos numéricos de sensores** por peticiones **HTTP REST (JSON)** y, al mismo tiempo:
1. Actualiza `dispositivo.ultima_conexion` (para que aparezca **En línea** en la app web).
2. Guarda el histórico en `lectura` y la última medición en `lectura_actual`.
3. Evalúa los umbrales de Jitomate Cherry y genera alertas automáticas en `alerta`.
4. Ejecuta `automation.py` para encolar órdenes en `comando_actuador` si algún actuador está en modo `automatico`.

---

## 1. Dispositivos y Sensores Registrados (Datos Iniciales)

| Nodo | MAC (`mac`) | `X-API-Key` (prueba) | Códigos de Sensor (`sensor_codigo`) |
| :--- | :--- | :--- | :--- |
| **ESP32 - Nodo 1** | `24:6F:28:AB:CD:01` | `password` | `SENS_TEMP_ZN`, `SENS_HUM_ZN`, `SENS_SUELO_ZN`, `SENS_LUZ_ZN` |
| **ESP32 - Nodo 2** | `24:6F:28:AB:CD:02` | `password` | `SENS_TEMP_ZS`, `SENS_HUM_ZS`, `SENS_SUELO_ZS`, `SENS_CO2_ZS` |

*(Si el equipo físico de ESP32 usa otras MACs, solo actualicen el campo `mac` en la tabla `dispositivo` de Supabase para que coincida).*

---

## 2. Endpoints para el ESP32

### A) Enviar lecturas de sensores
* **Método y ruta:** `POST /api/iot/lecturas`
* **Headers:**
  * `Content-Type: application/json`
  * `X-API-Key: password` *(o la clave configurada en `dispositivo.api_key_hash`)*
* **Body JSON:**
```json
{
  "mac": "24:6F:28:AB:CD:01",
  "lecturas": [
    { "sensor_codigo": "SENS_TEMP_ZN", "valor": 24.5 },
    { "sensor_codigo": "SENS_HUM_ZN", "valor": 66.2 },
    { "sensor_codigo": "SENS_SUELO_ZN", "valor": 72.0 },
    { "sensor_codigo": "SENS_LUZ_ZN", "valor": 41000.0 }
  ]
}
```

### B) Consultar comandos pendientes para actuadores
* **Método y ruta:** `GET /api/iot/comandos/24:6F:28:AB:CD:01`
* **Header:** `X-API-Key: password`
* **Respuesta:** lista de comandos con `comando_id`, `actuador_id`, `actuador_tipo`, `accion` (`encender` o `apagar`) y `duracion_seg`.

### C) Confirmar comando ejecutado
* **Método y ruta:** `PATCH /api/iot/comandos/{comando_id}/confirmar?mac=24:6F:28:AB:CD:01`
* **Header:** `X-API-Key: password`
* **Body JSON:**
```json
{ "estado": "ejecutado" }
```

---

## 3. Prueba rápida con `curl` (PowerShell / Terminal)

```bash
curl -X POST "http://127.0.0.1:8000/api/iot/lecturas" ^
  -H "Content-Type: application/json" ^
  -H "X-API-Key: password" ^
  -d "{\"mac\":\"24:6F:28:AB:CD:01\",\"lecturas\":[{\"sensor_codigo\":\"SENS_TEMP_ZN\",\"valor\":24.5}]}"
```

---

## 4. Ejemplo listo para ESP32 (Arduino C++)

Requiere las librerías `WiFi.h`, `HTTPClient.h` y `ArduinoJson`:

```cpp
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

const char* WIFI_SSID = "TU_WIFI";
const char* WIFI_PASS = "TU_PASS_WIFI";

// Cambia por la URL pública de Render o la IP de tu servidor local
const char* API_URL   = "http://192.168.1.100:8000/api/iot/lecturas";
const char* DEVICE_MAC = "24:6F:28:AB:CD:01";
const char* API_KEY    = "password";

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi conectado");
}

void enviarLecturas(float temp, float humAmb, float humSuelo, float lux) {
  if (WiFi.status() != WL_CONNECTED) return;

  HTTPClient http;
  http.begin(API_URL);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-API-Key", API_KEY);

  StaticJsonDocument<512> doc;
  doc["mac"] = DEVICE_MAC;
  JsonArray arr = doc.createNestedArray("lecturas");

  JsonObject l1 = arr.createNestedObject();
  l1["sensor_codigo"] = "SENS_TEMP_ZN";
  l1["valor"] = temp;

  JsonObject l2 = arr.createNestedObject();
  l2["sensor_codigo"] = "SENS_HUM_ZN";
  l2["valor"] = humAmb;

  JsonObject l3 = arr.createNestedObject();
  l3["sensor_codigo"] = "SENS_SUELO_ZN";
  l3["valor"] = humSuelo;

  JsonObject l4 = arr.createNestedObject();
  l4["sensor_codigo"] = "SENS_LUZ_ZN";
  l4["valor"] = lux;

  String body;
  serializeJson(doc, body);

  int httpCode = http.POST(body);
  String response = http.getString();
  Serial.printf("HTTP %d: %s\n", httpCode, response.c_str());
  http.end();
}

void loop() {
  // Reemplaza por las lecturas reales de tus sensores
  enviarLecturas(24.5, 66.2, 72.0, 41000.0);
  delay(30000); // Cada 30 segundos (intervalo_seg)
}
```
