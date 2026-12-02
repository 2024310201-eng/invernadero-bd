"""Pruebas unitarias del backend FastAPI sin dependencia de red ni sockets."""

import hashlib
import os
import sys
import unittest
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.main import app, health_check  # noqa: E402
from app.routers.control import attend_alert, create_actuator_command  # noqa: E402
from app.routers.dashboard import get_dashboard, get_sensor_history  # noqa: E402
from app.routers.iot import confirm_command, get_pending_commands, ingest_readings  # noqa: E402
from app.schemas import AlertAttendIn, CommandConfirmIn, CommandCreateIn, TelemetryBatchIn  # noqa: E402


class _FakeCursor:
    """Cursor en memoria que entrega respuestas preconfiguradas por consulta."""

    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self._current = None
        self.executed: list[tuple[str, object]] = []

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def execute(self, sql: str, params=None) -> None:
        self.executed.append((sql.strip(), params))
        self._current = self._responses.pop(0) if self._responses else None

    def fetchone(self):
        return self._current

    def fetchall(self):
        return self._current if self._current is not None else []


class _FakeConnection:
    """Conexión simulada para aislar las pruebas de Supabase."""

    def __init__(self, responses: list[object]) -> None:
        self.cursor_obj = _FakeCursor(responses)
        self.committed = False
        self.rolled_back = False

    def cursor(self) -> _FakeCursor:
        return self.cursor_obj

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


class InvernaderoApiTests(unittest.TestCase):
    """Casos de prueba para configuración, rutas, ingesta IoT y control."""

    def test_routes_are_registered_on_app(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        expected = {
            "/health",
            "/api/dashboard",
            "/api/lecturas/historial/{sensor_id}",
            "/api/iot/lecturas",
            "/api/iot/comandos/{mac}",
            "/api/iot/comandos/{comando_id}/confirmar",
            "/api/actuadores/{actuador_id}/comandos",
            "/api/alertas/{alerta_id}/atender",
        }
        self.assertTrue(expected.issubset(paths))

    def test_settings_build_dsn_adds_sslmode(self) -> None:
        settings = Settings(
            db_host="db.example.supabase.co",
            db_port=5432,
            db_name="postgres",
            db_user="postgres",
            db_pass="secret",
            database_url="",
            cors_origins=["*"],
            require_device_api_key=True,
        )
        self.assertIn("sslmode=require", settings.build_dsn())

        pooler = Settings(
            db_host="",
            db_port=6543,
            db_name="postgres",
            db_user="postgres",
            db_pass="",
            database_url="postgresql://user:pass@pooler.supabase.com:6543/postgres",
            cors_origins=["*"],
            require_device_api_key=True,
        )
        self.assertEqual(
            pooler.build_dsn(),
            "postgresql://user:pass@pooler.supabase.com:6543/postgres?sslmode=require",
        )

    def test_health_endpoint(self) -> None:
        body = health_check()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "invernadero-fastapi")

    def test_dashboard_and_history_endpoints(self) -> None:
        fake_conn = _FakeConnection(
            responses=[
                [{"sensor_id": 1, "sensor_codigo": "SENS_TEMP_ZN", "valor": 23.8, "estado_rango": "optimo"}],
                [],
                [{"id": 1, "nombre": "Bomba", "tipo": "bomba", "estado": "apagado"}],
            ]
        )
        body = get_dashboard(conn=fake_conn)
        self.assertTrue(body["success"])
        self.assertEqual(len(body["data"]["lecturas"]), 1)
        self.assertEqual(body["data"]["actuadores"][0]["tipo"], "bomba")

        missing_conn = _FakeConnection(responses=[None])
        with self.assertRaises(HTTPException) as ctx:
            get_sensor_history(sensor_id=999, limit=20, conn=missing_conn)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_ingest_readings_triggers_alert_when_out_of_threshold(self) -> None:
        api_key = "secret-esp32"
        api_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        os.environ["REQUIRE_DEVICE_API_KEY"] = "true"
        fake_conn = _FakeConnection(
            responses=[
                {
                    "id": 2,
                    "grupo_id": 1,
                    "zona_id": 2,
                    "nombre": "ESP32 - Nodo Zona Sur",
                    "mac": "24:6F:28:AB:CD:02",
                    "api_key_hash": api_hash,
                    "intervalo_seg": 30,
                    "estado": "activo",
                },
                None,
                {
                    "sensor_id": 5,
                    "sensor_codigo": "SENS_TEMP_ZS",
                    "magnitud_nombre": "Temperatura Ambiente",
                    "magnitud_unidad": "°C",
                    "zona_id": 2,
                    "zona_nombre": "Zona Sur",
                    "umbral_min": 18.0,
                    "umbral_max": 28.0,
                },
                None,
                None,
                {
                    "id": 99,
                    "tipo": "maximo",
                    "nivel": "alto",
                    "valor": 29.5,
                    "limite": 28.0,
                    "mensaje": "Temperatura Ambiente en Zona Sur: 29.50°C supera el máximo (28.00°C)",
                },
            ]
        )
        payload = TelemetryBatchIn(
            mac="24:6F:28:AB:CD:02",
            lecturas=[{"sensor_codigo": "SENS_TEMP_ZS", "valor": 29.5}],
        )
        body = ingest_readings(payload=payload, x_api_key=api_key, conn=fake_conn)
        self.assertTrue(fake_conn.committed)
        self.assertEqual(body["data"]["lecturas_guardadas"], 1)
        self.assertEqual(len(body["data"]["alertas_generadas"]), 1)
        self.assertEqual(body["data"]["alertas_generadas"][0]["tipo"], "maximo")

    def test_ingest_readings_rejects_bad_api_key_and_empty_batch(self) -> None:
        with self.assertRaises(ValidationError):
            TelemetryBatchIn(mac="24:6F:28:AB:CD:01", lecturas=[])

        api_hash = hashlib.sha256(b"correct-key").hexdigest()
        os.environ["REQUIRE_DEVICE_API_KEY"] = "true"
        fake_conn = _FakeConnection(
            responses=[
                {
                    "id": 1,
                    "grupo_id": 1,
                    "zona_id": 1,
                    "nombre": "ESP32 - Nodo Zona Norte",
                    "mac": "24:6F:28:AB:CD:01",
                    "api_key_hash": api_hash,
                    "intervalo_seg": 30,
                    "estado": "activo",
                }
            ]
        )
        payload = TelemetryBatchIn(
            mac="24:6F:28:AB:CD:01",
            lecturas=[{"sensor_codigo": "SENS_TEMP_ZN", "valor": 23.0}],
        )
        with self.assertRaises(HTTPException) as ctx:
            ingest_readings(payload=payload, x_api_key="wrong-key", conn=fake_conn)
        self.assertEqual(ctx.exception.status_code, 401)

    def test_commands_and_alerts_flow(self) -> None:
        fake_conn_create = _FakeConnection(
            responses=[
                {"id": 1, "grupo_id": 1, "nombre": "Bomba Norte"},
                {"id": 1},
                {
                    "id": 10,
                    "actuador_id": 1,
                    "accion": "encender",
                    "duracion_seg": 120,
                    "origen": "manual",
                    "estado": "pendiente",
                    "creado_en": "2026-11-30T17:00:00Z",
                },
            ]
        )
        resp_create = create_actuator_command(
            actuador_id=1,
            payload=CommandCreateIn(usuario_id=1, accion="encender", duracion_seg=120, origen="manual"),
            conn=fake_conn_create,
        )
        self.assertEqual(resp_create["data"]["estado"], "pendiente")
        self.assertTrue(fake_conn_create.committed)

        api_hash = hashlib.sha256(b"esp-key").hexdigest()
        fake_conn_poll = _FakeConnection(
            responses=[
                {
                    "id": 1,
                    "grupo_id": 1,
                    "zona_id": 1,
                    "nombre": "ESP32 - Nodo Zona Norte",
                    "mac": "24:6F:28:AB:CD:01",
                    "api_key_hash": api_hash,
                    "intervalo_seg": 30,
                    "estado": "activo",
                },
                None,
                [{"comando_id": 10, "actuador_id": 1, "accion": "encender"}],
            ]
        )
        resp_poll = get_pending_commands(mac="24:6F:28:AB:CD:01", x_api_key="esp-key", conn=fake_conn_poll)
        self.assertEqual(len(resp_poll["data"]["comandos"]), 1)

        fake_conn_confirm = _FakeConnection(
            responses=[
                {
                    "id": 1,
                    "grupo_id": 1,
                    "zona_id": 1,
                    "nombre": "ESP32 - Nodo Zona Norte",
                    "mac": "24:6F:28:AB:CD:01",
                    "api_key_hash": api_hash,
                    "intervalo_seg": 30,
                    "estado": "activo",
                },
                {"id": 10, "actuador_id": 1, "accion": "encender", "estado": "pendiente"},
                {
                    "id": 10,
                    "actuador_id": 1,
                    "accion": "encender",
                    "estado": "ejecutado",
                    "confirmado_en": "2026-11-30T17:01:00Z",
                },
                None,
            ]
        )
        resp_confirm = confirm_command(
            comando_id=10,
            payload=CommandConfirmIn(estado="ejecutado"),
            mac="24:6F:28:AB:CD:01",
            x_api_key="esp-key",
            conn=fake_conn_confirm,
        )
        self.assertEqual(resp_confirm["data"]["actuador_estado"], "encendido")
        self.assertTrue(fake_conn_confirm.committed)

        fake_conn_alert = _FakeConnection(
            responses=[
                {"id": 1},
                {"id": 99, "atendida": True, "atendida_por": 1, "atendida_en": "2026-11-30T17:02:00Z"},
            ]
        )
        resp_alert = attend_alert(alerta_id=99, payload=AlertAttendIn(usuario_id=1), conn=fake_conn_alert)
        self.assertTrue(resp_alert["data"]["atendida"])
        self.assertTrue(fake_conn_alert.committed)


if __name__ == "__main__":
    unittest.main()
