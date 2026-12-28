"""G2 (27 dic): el primer DM de un comentario solo sale si el chat está vacío. Con mensajes (de quien sean) no se
escribe; si no se puede leer el chat, tampoco. La bandeja (sin `solo_si_vacio`) sí escribe a quien escribió primero.
Chrome real sin ventana contra el Facebook falso (sin internet). SIN COMPROBAR con el Facebook real."""

from __future__ import annotations

import pytest

pytest.importorskip("patchright.sync_api", reason="Patchright no está instalado (uv sync --group perfil)")

from falso_facebook import Msg, Persona
from test_v2_dm import hacer, nav  # noqa: F401 — fixtures

from bot.agente.pantallas import ErrorPantalla
from bot.agente.pantallas.chat import enviar


def _con(hacer, **extra):  # noqa: F811
    return hacer(**{"999": Persona("999", "Ana López", **extra)})


def test_chat_vacio_se_escribe(hacer):  # noqa: F811
    ctx = _con(hacer)
    r = enviar(ctx, "999", "hola", marca="m", chat_url="/messages/t/999", solo_si_vacio=True)
    assert r.estado == "enviado" and [e["texto"] for e in ctx.enviados] == ["hola"]


@pytest.mark.parametrize("propio", [False, True])
def test_chat_con_mensajes_no_se_escribe(hacer, propio):  # noqa: F811
    ctx = _con(hacer, historial=[Msg(propio, "ya hablamos")])
    r = enviar(ctx, "999", "hola", marca="m", chat_url="/messages/t/999", solo_si_vacio=True)
    assert r.estado == "ya_hablado" and ctx.enviados == [] and "Enter" not in ctx.pulsados


def test_mensajes_que_tardan_en_salir_tambien_cuentan(hacer):  # noqa: F811
    ctx = _con(hacer, historial=[Msg(False, "hola, info")], lento_ms=1_200)
    r = enviar(ctx, "999", "hola", marca="m", chat_url="/messages/t/999", solo_si_vacio=True)
    assert r.estado == "ya_hablado" and ctx.enviados == []


def test_la_bandeja_si_escribe_a_quien_escribio_primero(hacer):  # noqa: F811
    ctx = _con(hacer, historial=[Msg(False, "hola, info")])
    r = enviar(ctx, "999", "aquí va la info", marca="", chat_url="/messages/t/999")
    assert r.estado == "enviado" and [e["texto"] for e in ctx.enviados] == ["aquí va la info"]


def test_sin_lista_de_mensajes_a_la_vista_no_se_escribe(hacer):  # noqa: F811
    """La ventanita del Facebook falso no tiene lista de mensajes: no se sabe si hay conversación → no se escribe."""
    ctx = hacer(**{"123": Persona("123", "Ana López", perfil_ventanita=True)})
    with pytest.raises(ErrorPantalla, match="no se escribe"):
        enviar(ctx, "123", "hola", marca="m", solo_si_vacio=True)
    assert ctx.enviados == []
