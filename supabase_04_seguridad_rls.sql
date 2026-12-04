-- ============================================================
--  SEGURIDAD: activa RLS en las tablas del invernadero
--  Sin políticas, los roles públicos de Supabase (anon, authenticated) no pueden
--  leer ni modificar filas. Laravel y FastAPI entran como propietario (postgres)
--  y no se ven afectados. No modifica datos y se puede ejecutar varias veces.
--
--  Para revertir una tabla: ALTER TABLE <tabla> DISABLE ROW LEVEL SECURITY;
-- ============================================================

BEGIN;

ALTER TABLE grupo            ENABLE ROW LEVEL SECURITY;
ALTER TABLE usuario          ENABLE ROW LEVEL SECURITY;
ALTER TABLE magnitud         ENABLE ROW LEVEL SECURITY;
ALTER TABLE cultivo          ENABLE ROW LEVEL SECURITY;
ALTER TABLE zona             ENABLE ROW LEVEL SECURITY;
ALTER TABLE umbral           ENABLE ROW LEVEL SECURITY;
ALTER TABLE dispositivo      ENABLE ROW LEVEL SECURITY;
ALTER TABLE sensor           ENABLE ROW LEVEL SECURITY;
ALTER TABLE actuador         ENABLE ROW LEVEL SECURITY;
ALTER TABLE lectura          ENABLE ROW LEVEL SECURITY;
ALTER TABLE lectura_actual   ENABLE ROW LEVEL SECURITY;
ALTER TABLE alerta           ENABLE ROW LEVEL SECURITY;
ALTER TABLE comando_actuador ENABLE ROW LEVEL SECURITY;

-- TRUNCATE no pasa por RLS: se retira a los roles públicos.
REVOKE TRUNCATE ON
    grupo, usuario, magnitud, cultivo, zona, umbral, dispositivo, sensor,
    actuador, lectura, lectura_actual, alerta, comando_actuador, cambio_modo
FROM anon, authenticated;

COMMIT;
