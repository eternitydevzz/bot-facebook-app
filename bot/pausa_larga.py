"""G3 (27 dic, como el bot de TikTok): tras una pausa larga no se atiende de golpe todo lo acumulado.

Si el canal lleva más de 48 h sin hacer nada (ni un DM ni una respuesta) y en la cola hay comentarios sin tocar de
hace más de 24 h, el bot atiende solo lo nuevo (lo comentado desde ese momento) y el panel pregunta cuánto atender de
lo acumulado: 24 h, 48 h, 72 h o 7 días (más no: a los 7 días el comentario caduca). Lo que queda fuera se descarta
(`saltado/pausa_larga`). Lo que ya tenía un paso hecho (DM o pública) se termina siempre.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta

from bot import config, db
from bot.canal import Canal
from bot.canal import clave as clave_canal
from bot.ritmo import _fecha, iso

log = logging.getLogger("bot.pausa_larga")

UMBRAL = timedelta(hours=48)  # sin ninguna acción en este tiempo, la pausa es «larga»
MINIMO = timedelta(hours=24)  # la opción más corta: si nada de la cola es más viejo, no hay nada que preguntar
OPCIONES = {"24h": timedelta(hours=24), "48h": timedelta(hours=48), "72h": timedelta(hours=72),
            "7d": timedelta(days=7)}
ETIQUETAS = {"24h": "Últimas 24 horas", "48h": "Últimas 48 horas", "72h": "Últimas 72 horas", "7d": "Últimos 7 días"}
CLAVE = "pausa_larga_desde"
MOTIVO = "pausa_larga"
# Un comentario que el bot aún no ha tocado: ni DM ni pública, ni hechos ni encargados ni en el aire.
SIN_TOCAR = ("estado = 'pendiente' AND motivo IS NULL AND dm_en IS NULL AND publica_en IS NULL "
             "AND dm_texto_id IS NULL AND publica_texto_id IS NULL")
FECHA = "COALESCE(comentado_en, recibido_en)"


def pendiente(conn: sqlite3.Connection, canal: Canal) -> datetime | None:
    """Desde cuándo se atiende solo lo nuevo, si la pregunta sigue sin contestar."""
    marca = config.leer(conn, clave_canal(canal, CLAVE))
    return _fecha(marca) if marca else None


def revisar(conn: sqlite3.Connection, ahora: datetime, canal: Canal) -> datetime | None:
    """Antes de tomar la cola: si falta contestar la pregunta (o toca hacerla ahora), desde qué momento se atiende."""
    marca = pendiente(conn, canal)
    if marca is not None:
        return marca
    # La última acción de verdad: por id hacia atrás, para no recorrer la tabla entera en cada vuelta.
    fila = conn.execute("SELECT hecho_en FROM acciones WHERE plataforma = ? AND resultado != 'simulado' "
                        "ORDER BY id DESC LIMIT 1", (canal.plataforma,)).fetchone()
    ultima = fila[0] if fila else None
    if ultima is None or ahora - _fecha(ultima) <= UMBRAL:
        return None
    viejos = conn.execute(f"SELECT COUNT(*) FROM comentarios WHERE plataforma = ? AND {SIN_TOCAR} AND {FECHA} < ?",
                          (canal.plataforma, iso(ahora - MINIMO))).fetchone()[0]
    if not viejos:
        return None
    config.guardar(conn, clave_canal(canal, CLAVE), iso(ahora))  # hace su propio commit
    with db.junto(conn):
        conn.execute("INSERT INTO eventos (tipo, detalle, creado_en, plataforma) VALUES ('pausa_larga', ?, ?, ?)",
                     (f"El bot estuvo más de 48 h sin trabajar y hay {viejos} comentario(s) de hace más de 24 h. Solo "
                      "atiende lo nuevo hasta que elijas en el panel cuánto atender de lo acumulado.", iso(ahora),
                      canal.plataforma))
    log.warning("Pausa larga en %s: %s comentarios acumulados; solo lo nuevo hasta que alguien elija", canal.nombre,
                viejos)
    return ahora


def acumulados(conn: sqlite3.Connection, ahora: datetime, canal: Canal) -> dict[str, int]:
    """Para el panel: cuántos comentarios sin tocar entran en cada opción (más el total, en `todos`)."""
    def n(desde: str | None) -> int:
        sql = f"SELECT COUNT(*) FROM comentarios WHERE plataforma = ? AND {SIN_TOCAR}"
        args: tuple = (canal.plataforma,)
        if desde:
            sql, args = sql + f" AND {FECHA} >= ?", args + (desde,)
        return conn.execute(sql, args).fetchone()[0]

    return {"todos": n(None), **{k: n(iso(ahora - d)) for k, d in OPCIONES.items()}}


def elegir(conn: sqlite3.Connection, opcion: str, ahora: datetime, canal: Canal) -> int:
    """La respuesta del panel: lo comentado antes de `ahora - opción` y sin tocar se descarta; el resto vuelve a la
    cola normal. Devuelve cuántos se descartaron. Sin pregunta pendiente u opción desconocida: no hace nada (-1)."""
    if opcion not in OPCIONES or pendiente(conn, canal) is None:
        return -1
    with db.junto(conn, inmediata=True):
        fuera = conn.execute(
            f"UPDATE comentarios SET estado = 'saltado', motivo = ?, listo_desde = NULL, actualizado_en = ? "
            f"WHERE plataforma = ? AND {SIN_TOCAR} AND {FECHA} < ?",
            (MOTIVO, iso(ahora), canal.plataforma, iso(ahora - OPCIONES[opcion]))).rowcount
        conn.execute("INSERT INTO eventos (tipo, detalle, creado_en, plataforma) VALUES ('pausa_larga_elegida', ?, ?, "
                     "?)", (f"Elegido en el panel: atender «{ETIQUETAS[opcion]}». {fuera} comentario(s) más viejos "
                            "quedan sin atender.", iso(ahora), canal.plataforma))
    config.guardar(conn, clave_canal(canal, CLAVE), "")
    log.info("Pausa larga en %s: se atiende «%s»; %s descartados", canal.nombre, opcion, fuera)
    return fuera
