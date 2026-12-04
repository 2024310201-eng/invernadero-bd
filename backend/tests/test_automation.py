"""Pruebas de las reglas automáticas sin base de datos."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.automation import decide, is_on, run_automation  # noqa: E402


class _Cursor:
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.current = None
        self.executed: list[tuple[str, tuple]] = []

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *args) -> None:
        return None

    def execute(self, sql: str, params=None) -> None:
        self.executed.append((sql, params))
        self.current = self.responses.pop(0) if self.responses else None
        if isinstance(self.current, Exception):
            raise self.current

    def fetchone(self):
        return self.current

    def fetchall(self):
        return self.current or []


class _Connection:
    def __init__(self, responses: list[object]) -> None:
        self.cur = _Cursor(responses)
        self.committed = self.rolled_back = False

    def cursor(self) -> _Cursor:
        return self.cur

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


def _actuator(**changes) -> dict:
    return {"id": 1, "grupo_id": 1, "tipo": "bomba", "estado": "apagado", "hora": 12, "usuario_id": 7, **changes}


SOIL_DRY = [{"codigo": "HUM_SUELO", "valor": 60, "minimo": 65, "maximo": 85}]
SOIL_DEADBAND = [{"codigo": "HUM_SUELO", "valor": 66, "minimo": 65, "maximo": 85}]


class AutomationTests(unittest.TestCase):
    def _inserts(self, conn: _Connection) -> list[tuple]:
        return [params for sql, params in conn.cur.executed if "INSERT INTO comando_actuador" in sql]

    def test_decisions(self) -> None:
        cases = [
            (("bomba", False, 64.9, 65, 85, 12), "encender"),
            (("bomba", False, 65, 65, 85, 12), None),
            (("bomba", True, 66.9, 65, 85, 12), None),
            (("bomba", True, 67, 65, 85, 12), "apagar"),
            (("bomba", True, None, None, None, 12), "apagar"),
            (("bomba", False, None, None, None, 12), None),
            (("ventilador", False, 28.1, 18, 28, 12), "encender"),
            (("ventilador", True, 27.5, 18, 28, 12), None),
            (("ventilador", True, 27, 18, 28, 12), "apagar"),
            (("calefactor", False, 17.9, 18, 28, 3), "encender"),
            (("lampara", False, 100, 15000, 65000, 19), "encender"),
            (("lampara", False, 100, 15000, 65000, 20), None),
            (("lampara", True, 100, 15000, 65000, 20), "apagar"),
            (("otro", False, 0, 10, 20, 12), None),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertEqual(decide(*args), expected)

    def test_failed_order_keeps_previous_state(self) -> None:
        self.assertTrue(is_on("error", "apagar"))
        self.assertFalse(is_on("error", "encender"))

    def test_dry_soil_queues_order_with_safety_limit(self) -> None:
        conn = _Connection([[_actuator()], SOIL_DRY, None])
        run_automation(conn, 1)
        self.assertEqual(self._inserts(conn), [(1, 7, 1, "encender", 300, 7, 1)])
        self.assertTrue(conn.committed)

    def test_rules_cover_the_whole_greenhouse(self) -> None:
        conn = _Connection([[_actuator()], SOIL_DRY, None])
        run_automation(conn, 4)
        for sql, params in conn.cur.executed[:2]:
            self.assertEqual(params, (4,))
            self.assertIn("grupo_id = %s", sql)
            self.assertNotIn("zona_id = %s", sql)

    def test_expired_order_is_renewed_until_recovery(self) -> None:
        last = {"accion": "encender", "estado": "ejecutado", "vencida": True, "reciente": False}
        conn = _Connection([[_actuator(estado="encendido")], SOIL_DEADBAND, last])
        run_automation(conn, 1)
        self.assertEqual(self._inserts(conn)[0][3:5], ("encender", 300))

    def test_recent_failure_waits_before_retrying(self) -> None:
        last = {"accion": "encender", "estado": "fallido", "vencida": False, "reciente": True}
        conn = _Connection([[_actuator(estado="error")], SOIL_DRY, last])
        run_automation(conn, 1)
        self.assertEqual(self._inserts(conn), [])

    def test_error_is_contained(self) -> None:
        conn = _Connection([RuntimeError("columna inexistente")])
        with self.assertLogs("app.automation", level="ERROR"):
            run_automation(conn, 1)
        self.assertTrue(conn.rolled_back)


if __name__ == "__main__":
    unittest.main()
