"""Mejoras del 27 dic (fase G del plan), copiadas del bot de TikTok. Todo con el Facebook falso: nada de esto está
probado con el Facebook real."""

from __future__ import annotations

import logging

import pytest

from bot import registro
from bot.agente import trabajos as trabajos_agente
from bot.agente.pantallas import lectura_directa
from bot.conversacion import extraer_telefono

# ---------------------------------------------------------------- G1: lectura directa con cabeceras de navegador


def test_g1_la_pagina_se_pide_con_cabeceras_de_navegador(monkeypatch):
    pedidas = {}

    class Http:
        def get(self, url, headers=None, **_k):
            pedidas.update(headers or {})
            return type("R", (), {"ok": False, "status": 400})()

    class Ctx:
        cuenta_id, carga_ms = "100", 5_000

    monkeypatch.setattr(lectura_directa, "_http", lambda _ctx: Http())
    assert lectura_directa.leer_directo(Ctx(), "https://www.facebook.com/5", set()) is None
    assert pedidas["Sec-Fetch-Site"] == "none" and pedidas["Sec-Fetch-Mode"] == "navigate"
    assert pedidas["Sec-Fetch-Dest"] == "document" and pedidas["Sec-Fetch-User"] == "?1"
    assert pedidas["Upgrade-Insecure-Requests"] == "1" and pedidas["Accept"].startswith("text/html")


# ---------------------------------------------------------------- G4: cookies fuera de los registros

COOKIE = "Cookie: datr=AAA111; sb=BBB222; c_user=100012345; xs=44%3Asecreto%3A2; fr=0abcSECRETO.xyz; wd=1280x720"


def test_g4_tapar_quita_las_cookies_de_sesion():
    limpio = registro.tapar(f"APIRequestContext.get: connect ECONNRESET\nCall log:\n  - {COOKIE}")
    for secreto in ("AAA111", "BBB222", "100012345", "secreto", "SECRETO"):
        assert secreto not in limpio
    assert "xs=[quitado]" in limpio and "c_user=[quitado]" in limpio and "wd=1280x720" in limpio


@pytest.mark.parametrize("texto", ["https://x.com/?ref=1&fr=2", "utm_content=perfil-5", "taxs=3", "la web usb=4"])
def test_g4_tapar_no_toca_lo_que_no_es_cookie(texto):
    assert registro.tapar(texto) == texto


def test_g4_el_archivo_de_registro_y_el_error_del_agente_salen_tapados(tmp_path):
    log = registro.configurar(tmp_path, consola=False, nombre="x.log", origenes=("prueba_g4",))
    try:
        log.info("Lectura directa falló (%s)", COOKIE)
        try:
            raise RuntimeError(COOKIE)
        except RuntimeError:
            log.exception("con traza")
        for h in logging.getLogger("prueba_g4").handlers:
            h.flush()
        escrito = (tmp_path / "x.log").read_text(encoding="utf-8")
    finally:
        registro.limpiar(("prueba_g4",))
    assert "secreto" not in escrito and "100012345" not in escrito and "xs=[quitado]" in escrito
    assert "secreto" not in trabajos_agente.error("antes_de_enviar", COOKIE)["detalle"]
    assert "secreto" not in trabajos_agente.parada("desconocido", True, COOKIE)["detalle"]


# ---------------------------------------------------------------- G10: teléfonos desde 8 cifras


@pytest.mark.parametrize("texto, esperado", [("mi numero 7012 3456", "70123456"), ("22345678", "22345678"),
                                             ("+503 7012 3456", "+50370123456")])
def test_g10_telefonos_de_8_cifras(texto, esperado):
    assert extraer_telefono(texto) == esperado


@pytest.mark.parametrize("texto", ["1234567", "123 456", "00000000", "tengo 25 años"])
def test_g10_menos_de_8_cifras_no_es_telefono(texto):
    assert extraer_telefono(texto) is None
