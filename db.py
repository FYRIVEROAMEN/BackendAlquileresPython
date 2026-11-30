import sqlite3

NOMBRE_DB = "mar_del_tuyu.db"


def obtener_conexion():
  # Abre o crea el archivo mar_del_tuyu.db en la carpeta del proyecto
  conexion = sqlite3.connect(NOMBRE_DB)
  # Permite acceder a cada columna por su nombre (como un diccionario)
  conexion.row_factory = sqlite3.Row
  return conexion


def crear_tablas():
  conexion = obtener_conexion()
  cursor = conexion.cursor()

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS reservas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reserva_id INTEGER NOT NULL,
            fecha_programada TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            encargado TEXT,
            notas TEXT
        )
    """)

  conexion.commit()
  conexion.close()