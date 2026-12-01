import os
import psycopg
from psycopg.rows import dict_row


def obtener_conexion():
  # Lee la URL de Supabase que vas a cargar en Render
  database_url = os.environ.get("DATABASE_URL")
  if not database_url:
    raise RuntimeError("Falta configurar la variable de entorno DATABASE_URL")

  # Se conecta a PostgreSQL y devuelve cada fila como diccionario (ej: fila["id"])
  return psycopg.connect(database_url, row_factory=dict_row)


def crear_tablas():
  conexion = obtener_conexion()
  cursor = conexion.cursor()

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS reservas (
            id SERIAL PRIMARY KEY,
            inquilino_nombre TEXT NOT NULL,
            fecha_ingreso TEXT NOT NULL,
            fecha_egreso TEXT NOT NULL,
            noches INTEGER NOT NULL,
            tarifa_diaria INTEGER NOT NULL DEFAULT 70000,
            descuento INTEGER NOT NULL DEFAULT 0,
            motivo_descuento TEXT,
            monto_total INTEGER NOT NULL,
            medio_pago TEXT NOT NULL,
            estado_pago TEXT NOT NULL,
            hermano_responsable TEXT NOT NULL
        )
    """)

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS movimientos_caja (
            id SERIAL PRIMARY KEY,
            tipo TEXT NOT NULL,
            monto INTEGER NOT NULL,
            medio_pago TEXT NOT NULL,
            fecha TEXT NOT NULL,
            concepto TEXT NOT NULL,
            reserva_id INTEGER
        )
    """)

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS limpiezas (
            id SERIAL PRIMARY KEY,
            reserva_id INTEGER NOT NULL,
            fecha_programada TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            encargado TEXT,
            notas TEXT
        )
    """)

  conexion.commit()
  cursor.close()
  conexion.close()