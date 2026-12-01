from contextlib import contextmanager
from datetime import date
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from db import crear_tablas, obtener_conexion

app = FastAPI(title="Alquileres Mar del Tuyú")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@contextmanager
def db_cursor():
  conexion = obtener_conexion()
  cursor = conexion.cursor()
  try:
    yield cursor
    conexion.commit()
  except Exception:
    conexion.rollback()
    raise
  finally:
    conexion.close()


@app.on_event("startup")
def al_iniciar():
  crear_tablas()


class ReservaEntrada(BaseModel):
  inquilino_nombre: str
  fecha_ingreso: date
  fecha_egreso: date
  tarifa_diaria: int = 70000
  descuento: int = 0
  motivo_descuento: str | None = None
  medio_pago: str
  estado_pago: str
  monto_abonado: int = 0
  saldo_pendiente: int | None = None
  hermano_responsable: str


class ActualizarPagoEntrada(BaseModel):
  estado_pago: str
  medio_pago: str | None = None
  monto_abonado: int | None = None


class MovimientoEntrada(BaseModel):
  tipo: str
  monto: int
  medio_pago: str
  fecha: date
  concepto: str
  reserva_id: int | None = None


class LimpiezaEntrada(BaseModel):
  reserva_id: int
  fecha_programada: date
  estado: str = "pendiente"
  encargado: str | None = None
  notas: str | None = None


class ActualizarLimpiezaEntrada(BaseModel):
  estado: str
  encargado: str | None = None
  notas: str | None = None


def _calcular_montos_reserva(
    noches: int,
    tarifa_diaria: int,
    descuento: int,
    estado_pago: str,
    monto_abonado: int = 0,
):
  monto_total = max(0, (noches * tarifa_diaria) - descuento)
  estado_norm = (estado_pago or "").strip().lower()

  if estado_norm == "pagado":
    abonado = monto_total
  elif estado_norm == "pendiente":
    abonado = 0
  else:
    abonado = max(0, min(monto_total, int(monto_abonado or 0)))

  pendiente = max(0, monto_total - abonado)
  return monto_total, abonado, pendiente


def _registrar_ingreso_reserva(
    cursor,
    reserva_id: int,
    inquilino: str,
    monto: int,
    medio_pago: str,
    fecha_str: str,
    etiqueta: str,
):
  if monto <= 0:
    return
  cursor.execute(
      """
      INSERT INTO movimientos_caja (tipo, monto, medio_pago, fecha, concepto, reserva_id)
      VALUES (%s, %s, %s, %s, %s, %s)
      """,
      (
          "ingreso",
          int(monto),
          medio_pago,
          fecha_str,
          f"{etiqueta} - {inquilino}",
          reserva_id,
      ),
  )


@app.get("/")
def inicio():
  return {"mensaje": "API de Mar del Tuyú funcionando"}


@app.post("/reservas")
def crear_reserva(reserva: ReservaEntrada):
  noches = (reserva.fecha_egreso - reserva.fecha_ingreso).days
  if noches <= 0:
    raise HTTPException(
        status_code=400,
        detail="La fecha de egreso debe ser posterior a la de ingreso",
    )

  monto_total, abonado, pendiente = _calcular_montos_reserva(
      noches=noches,
      tarifa_diaria=reserva.tarifa_diaria,
      descuento=reserva.descuento,
      estado_pago=reserva.estado_pago,
      monto_abonado=reserva.monto_abonado,
  )

  with db_cursor() as cursor:
    # < y > permiten que un nuevo inquilino entre el mismo día que sale el anterior
    cursor.execute(
        """
        SELECT id, inquilino_nombre, fecha_ingreso, fecha_egreso
        FROM reservas
        WHERE fecha_ingreso < %s AND fecha_egreso > %s
        """,
        (str(reserva.fecha_egreso), str(reserva.fecha_ingreso)),
    )
    choque = cursor.fetchone()
    if choque:
      raise HTTPException(
          status_code=400,
          detail=(
              f"Fechas ocupadas por {choque['inquilino_nombre']} "
              f"({choque['fecha_ingreso']} al {choque['fecha_egreso']})"
          ),
      )

    cursor.execute(
        """
        INSERT INTO reservas (
            inquilino_nombre, fecha_ingreso, fecha_egreso, noches,
            tarifa_diaria, descuento, motivo_descuento, monto_total,
            medio_pago, estado_pago, hermano_responsable
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            reserva.inquilino_nombre,
            str(reserva.fecha_ingreso),
            str(reserva.fecha_egreso),
            noches,
            reserva.tarifa_diaria,
            reserva.descuento,
            reserva.motivo_descuento,
            monto_total,
            reserva.medio_pago,
            reserva.estado_pago,
            reserva.hermano_responsable,
        ),
    )
    nuevo_id = cursor.fetchone()["id"]

    if abonado > 0:
      etiqueta = (
          "Pago reserva"
          if reserva.estado_pago.strip().lower() == "pagado"
          else "Seña reserva"
      )
      _registrar_ingreso_reserva(
          cursor=cursor,
          reserva_id=nuevo_id,
          inquilino=reserva.inquilino_nombre,
          monto=abonado,
          medio_pago=reserva.medio_pago,
          fecha_str=str(reserva.fecha_ingreso),
          etiqueta=etiqueta,
      )

  return {
      "id": nuevo_id,
      "noches": noches,
      "monto_total": monto_total,
      "monto_abonado": abonado,
      "saldo_pendiente": pendiente,
  }


@app.get("/reservas")
def listar_reservas():
  with db_cursor() as cursor:
    cursor.execute("SELECT * FROM reservas ORDER BY fecha_ingreso ASC")
    filas = cursor.fetchall()
  return [dict(fila) for fila in filas]


@app.patch("/reservas/{reserva_id}/pago")
def actualizar_pago_reserva(reserva_id: int, datos: ActualizarPagoEntrada):
  with db_cursor() as cursor:
    cursor.execute("SELECT * FROM reservas WHERE id = %s", (reserva_id,))
    reserva = cursor.fetchone()
    if not reserva:
      raise HTTPException(status_code=404, detail="Reserva no encontrada")

    medio = datos.medio_pago or reserva["medio_pago"]
    cursor.execute(
        "UPDATE reservas SET estado_pago = %s, medio_pago = %s WHERE id = %s",
        (datos.estado_pago, medio, reserva_id),
    )

    if datos.estado_pago.strip().lower() == "pagado":
      cursor.execute(
          """
          SELECT COALESCE(SUM(monto), 0) AS ya_cobrado
          FROM movimientos_caja
          WHERE reserva_id = %s AND tipo = 'ingreso'
          """,
          (reserva_id,),
      )
      ya_cobrado = int(cursor.fetchone()["ya_cobrado"] or 0)
      restante = max(0, int(reserva["monto_total"] or 0) - ya_cobrado)
      if restante > 0:
        _registrar_ingreso_reserva(
            cursor=cursor,
            reserva_id=reserva_id,
            inquilino=reserva["inquilino_nombre"],
            monto=restante,
            medio_pago=medio,
            fecha_str=str(date.today()),
            etiqueta="Saldo pago reserva",
        )

  return {
      "id": reserva_id,
      "estado_pago": datos.estado_pago,
      "mensaje": "Pago actualizado",
  }


@app.post("/movimientos")
def crear_movimiento(mov: MovimientoEntrada):
  if mov.tipo not in ("ingreso", "egreso"):
    raise HTTPException(
        status_code=400, detail="El tipo debe ser 'ingreso' o 'egreso'"
    )

  with db_cursor() as cursor:
    cursor.execute(
        """
        INSERT INTO movimientos_caja (tipo, monto, medio_pago, fecha, concepto, reserva_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            mov.tipo,
            mov.monto,
            mov.medio_pago,
            str(mov.fecha),
            mov.concepto,
            mov.reserva_id,
        ),
    )
    nuevo_id = cursor.fetchone()["id"]

  return {"id": nuevo_id, "mensaje": f"{mov.tipo.capitalize()} registrado"}


@app.get("/movimientos")
def listar_movimientos():
  with db_cursor() as cursor:
    cursor.execute(
        "SELECT * FROM movimientos_caja ORDER BY fecha DESC, id DESC"
    )
    filas = cursor.fetchall()
  return [dict(fila) for fila in filas]


@app.delete("/movimientos/{mov_id}")
def eliminar_movimiento(mov_id: int):
  with db_cursor() as cursor:
    cursor.execute("DELETE FROM movimientos_caja WHERE id = %s", (mov_id,))
    if cursor.rowcount == 0:
      raise HTTPException(status_code=404, detail="Movimiento no encontrado")
  return {"id": mov_id, "mensaje": "Movimiento eliminado"}


@app.delete("/reservas/{reserva_id}")
def eliminar_reserva(reserva_id: int):
  with db_cursor() as cursor:
    cursor.execute("DELETE FROM reservas WHERE id = %s", (reserva_id,))
    if cursor.rowcount == 0:
      raise HTTPException(status_code=404, detail="Reserva no encontrada")
  return {"id": reserva_id, "mensaje": "Reserva eliminada"}


@app.post("/limpiezas")
def crear_limpieza(limpieza: LimpiezaEntrada):
  with db_cursor() as cursor:
    cursor.execute(
        """
        INSERT INTO limpiezas (reserva_id, fecha_programada, estado, encargado, notas)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            limpieza.reserva_id,
            str(limpieza.fecha_programada),
            limpieza.estado,
            limpieza.encargado,
            limpieza.notas,
        ),
    )
    nuevo_id = cursor.fetchone()["id"]
  return {"id": nuevo_id, "mensaje": "Limpieza programada"}


@app.get("/limpiezas")
def listar_limpiezas():
  with db_cursor() as cursor:
    cursor.execute("SELECT * FROM limpiezas ORDER BY fecha_programada ASC")
    filas = cursor.fetchall()
  return [dict(fila) for fila in filas]


@app.patch("/limpiezas/{limpieza_id}")
def actualizar_limpieza(limpieza_id: int, datos: ActualizarLimpiezaEntrada):
  with db_cursor() as cursor:
    cursor.execute(
        """
        UPDATE limpiezas
        SET estado = %s, encargado = COALESCE(%s, encargado), notas = COALESCE(%s, notas)
        WHERE id = %s
        """,
        (datos.estado, datos.encargado, datos.notas, limpieza_id),
    )
    if cursor.rowcount == 0:
      raise HTTPException(status_code=404, detail="Limpieza no encontrada")
  return {"id": limpieza_id, "estado": datos.estado} 