# 🌱 Proyecto Integrador — Invernadero Inteligente (IoT)
### Monitoreo y Automatización para Cultivo de Jitomate Cherry (*Solanum lycopersicum var. cerasiforme*)

**Institución:** Universidad Tecnológica de Querétaro (UTEQ)  
**Materia:** Formulación de Proyectos de Tecnología  
**Profesor:** M. C. y T. Tito Villalobos Cruz (`tito.villalobos@uteq.edu.mx`)

---

## 👥 Equipo de Base de Datos y Backend
* **Cesar Oswaldo Medina Ornelas** (Líder de Proyecto)
* **Iker Aarón Razo Roa**
* **Jazmin Velazquez Cruz**
* **Viviana López Álvarez**
* **Susana Elizabeth Soforo Medrano**

---

## 🏗️ Arquitectura Técnica
* **Backend:** Python + **FastAPI**
* **Base de Datos:** PostgreSQL en **Supabase**
* **Comunicación del microcontrolador (ESP32):** Peticiones **HTTP REST (JSON)**
* **Tipo de datos:** **Solo datos numéricos de sensores** (`TEMP`, `HUM_AMB`, `HUM_SUELO`, `LUZ`, `CO2`)

---

## 🗄️ Base de Datos (Supabase / PostgreSQL)
La base de datos consta de **13 tablas normalizadas** según el diagrama Entidad-Relación:

1. `grupo`: Tenant/organización raíz del invernadero.
2. `usuario`: Credenciales, roles (`admin`, `operador`, `visor`) y control de acceso.
3. `magnitud`: Variables ambientales medidas (Temperatura, Humedad relativa, Humedad de sustrato, Lux, CO2).
4. `cultivo`: Registro agronómico (Jitomate Cherry).
5. `zona`: Áreas físicas del invernadero (Zona Norte vegetativa, Zona Sur fructificación).
6. `umbral`: Límites agronómicos mín/máx permitidos por cultivo y magnitud.
7. `dispositivo`: Hardware IoT (Microcontroladores ESP32, MAC, API key hash, intervalo).
8. `sensor`: Sensores físicos (DHT22, SHT31-D, Capacitivo v1.2, BH1750, SCD30).
9. `actuador`: Dispositivos de control (Extractores, Bombas de riego, Lámparas LED).
10. `lectura`: **Histórico completo de telemetría IoT**.
11. `lectura_actual`: Caché de alta velocidad con la última lectura por sensor.
12. `alerta`: Disparador de eventos cuando una variable sale de los umbrales seguros.
13. `comando_actuador`: Auditoría de órdenes enviadas a actuadores (manual o automático).

### Scripts SQL Incluidos:
* [`supabase_01_create_database.sql`](./supabase_01_create_database.sql): DDL completo con tipos ENUM personalizados, llaves foráneas, índices y constraints.
* [`supabase_02_seed_data.sql`](./supabase_02_seed_data.sql): Carga de datos iniciales, calibraciones y mediciones de prueba.
* [`supabase_03_integracion.sql`](./supabase_03_integracion.sql): Integración con el panel web (`actuador.modo`, tabla `cambio_modo`, `remember_token` e índice de histórico).
* [`supabase_04_seguridad_rls.sql`](./supabase_04_seguridad_rls.sql): Activación de Row Level Security (RLS) para cerrar el acceso público anónimo en Supabase.

---

## ⚙️ Backend en Python + FastAPI
El backend está desarrollado en **Python** con **FastAPI** y se conecta a Supabase mediante **psycopg** con SSL obligatorio (`sslmode=require`).

### Estructura del Backend:
```text
backend/
├── requirements.txt          # Dependencias Python (FastAPI, Uvicorn, psycopg, Pydantic)
├── test_db.py                # Script CLI para verificar conectividad con Supabase
├── app/
│   ├── main.py               # Aplicación FastAPI, CORS, /health y documentación /docs
│   ├── config.py             # Carga de variables .env y DSN de Supabase
│   ├── db.py                 # Conexión PostgreSQL por petición
│   ├── schemas.py            # Validación de payloads JSON (ESP32 y control web)
│   ├── automation.py         # Reglas automáticas de control por umbrales
│   └── routers/
│       ├── dashboard.py      # GET /api/dashboard y GET /api/lecturas/historial/{sensor_id}
│       ├── iot.py            # POST /api/iot/lecturas, GET /api/iot/comandos/{mac}, PATCH confirmar
│       └── control.py        # POST /api/actuadores/{id}/comandos y PATCH /api/alertas/{id}/atender
└── tests/
    ├── test_api.py           # Pruebas unitarias de los endpoints
    └── test_automation.py    # Pruebas de reglas automáticas
```

### Integración ESP32 y Despliegue:
* Guía completa con ejemplos JSON, `curl` y código Arduino C++ para ESP32: [`ESP32_INTEGRACION.md`](./ESP32_INTEGRACION.md).
* Configuración lista para desplegar gratis en Render: [`render.yaml`](./render.yaml).

### Configuración y Ejecución Local:
1. Copia `.env.example` a `.env` y coloca tu contraseña real de Supabase:
   ```bash
   cp .env.example .env
   ```
2. Instala dependencias (si aún no están instaladas):
   ```bash
   pip install -r backend/requirements.txt
   ```
3. Verifica la conexión a Supabase:
   ```bash
   python backend/test_db.py
   ```
4. Inicia el servidor FastAPI:
   ```bash
   uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
   ```
   * Documentación interactiva (Swagger UI): `http://localhost:8000/docs`
   * Dashboard JSON: `http://localhost:8000/api/dashboard`
   * Verificación de salud: `http://localhost:8000/health`

---

## 📄 Documentación Adjunta
* [`DIAGRAMA ENTIDAD RELACIÓN.pdf`](./DIAGRAMA%20ENTIDAD%20RELACIÓN.pdf): Diagrama conceptual y relacional completo.
* [`EDTS BD.pdf`](./EDTS%20BD.pdf): Estructura de Desglose de Trabajo (EDT).
* [`Reporte de metodología_Base de Datos (2).pdf`](./Reporte%20de%20metodología_Base%20de%20Datos%20(2).pdf): Justificación, alcance y metodología técnica.
