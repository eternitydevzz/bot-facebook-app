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


# =================================================================== lado del servidor (cola, bandeja, panel)

import random  # noqa: E402
from datetime import timedelta  # noqa: E402

from canal_falso import POST_PERFIL, meter_perfil  # noqa: E402
from conftest import AHORA, meter_comentario  # noqa: E402
from conftest import PAGINA as PAGE_ID  # noqa: E402
from test_azar_y_frenos import cliente_admin, correos, dm_primero  # noqa: E402, F401 (fixtures)
from test_v2_orden import Falso, base, canal, falso, fila, meter, uno  # noqa: E402, F401 (fixtures)

from bot import config, pausa_larga, procesar, reglas, textos  # noqa: E402
from bot.agente.pantallas import vigia  # noqa: E402
from bot.canal import PAGINA, PERFIL, ErrorPerfil, ParadaCanal  # noqa: E402
from bot.graph import ErrorRed  # noqa: E402
from bot.perfil import bandeja, detector  # noqa: E402
from bot.perfil import freno as freno_perfil  # noqa: E402
from bot.perfil import remoto, trabajos  # noqa: E402

SIN_DM = textos.TEXTOS_DE_FABRICA["respuesta_sin_dm"][0]


def _en_otra_publicacion(conn, canal, n, persona="777"):  # noqa: F811
    if canal is PAGINA:
        return meter_comentario(conn, f"c{n}", f"Persona {persona}", post=f"{PAGE_ID}_2", user_id=f"psid-{persona}")
    return meter_perfil(conn, n, persona=persona, post="perfil:600")


def _completo(conn, falso, cid, canal, ahora=AHORA):  # noqa: F811
    """Los dos pasos de un comentario, con sus 5-20 s entre medias."""
    uno(conn, falso, cid, canal, ahora)
    return uno(conn, falso, cid, canal, ahora + timedelta(seconds=25))


# ---------------------------------------------------------------- G2: nunca un segundo primer DM


def test_g2_en_otra_publicacion_solo_publica_sin_segundo_dm(base, falso, canal):  # noqa: F811
    assert _completo(base, falso, meter(base, canal, 1), canal) == "completado"
    otro = _en_otra_publicacion(base, canal, 2)
    assert _completo(base, falso, otro, canal, AHORA + timedelta(minutes=5)) == "completado"
    assert falso.pasos.count("dm") == 1 and falso.pasos.count("responder") == 2
    assert fila(base, otro)["motivo"] == procesar.YA_HABLADO and fila(base, otro)["dm_en"] is None
    assert "Escríbeme" in falso.de("responder_comentario")[1][1]  # G9: esa pública no promete un mensaje


def test_g2_con_dm_primero_tampoco_hay_segundo_dm(base, falso, canal, dm_primero):  # noqa: F811
    _completo(base, falso, meter(base, canal, 1), canal)
    otro = _en_otra_publicacion(base, canal, 2)
    _completo(base, falso, otro, canal, AHORA + timedelta(minutes=5))
    assert falso.pasos.count("dm") == 1 and fila(base, otro)["publica_en"] is not None


def test_g2_quien_ya_escribio_por_messenger_no_recibe_dm_en_frio(base, falso, canal):  # noqa: F811
    cid = meter(base, canal, 1)
    with base:
        base.execute("INSERT INTO mensajes (user_id, de, texto, creado_en, plataforma) VALUES (?, 'persona', 'hola', "
                     "?, ?)", (fila(base, cid)["user_id"], "2026-11-24T10:00:00+00:00", canal.plataforma))
    assert _completo(base, falso, cid, canal) == "completado"
    assert falso.pasos == ["responder"] and fila(base, cid)["motivo"] == procesar.YA_HABLADO


def test_g2_el_agente_encuentra_el_chat_con_mensajes(base, dm_primero, correos):  # noqa: F811
    """Perfil, DM primero: el chat ya tenía mensajes → no se escribe, no cuenta como fallo, la pública pide que
    escriba la persona, y a esa persona no se le vuelve a intentar el DM en otra publicación."""
    f = Falso("perfil:100200300")
    f.poner("enviar_dm_comentario", ErrorPerfil("destinatario_restringido", "perfil/ya_hablado", "ya tenía mensajes"))
    cid = meter_perfil(base, 1)
    assert uno(base, f, cid, PERFIL) == "dm_enviado"
    assert uno(base, f, cid, PERFIL, AHORA + timedelta(seconds=25)) == "completado"
    c = fila(base, cid)
    assert c["dm_en"] is None and c["motivo"] == procesar.YA_HABLADO
    assert f.de("responder_comentario")[0][1] == textos.rellenar(SIN_DM, "Ana", None, "Salvaje")
    assert not config.leer(base, "perfil_dm_parado")
    otro = meter_perfil(base, 2, post="perfil:600")
    _completo(base, f, otro, PERFIL, AHORA + timedelta(minutes=5))
    assert f.pasos.count("dm") == 1 and reglas.ya_hablado(base, "perfil:777")


def test_g2_el_resultado_ya_hablado_del_agente_no_es_una_parada():
    assert not remoto.pudo_salir({"error": "cerrado", "detalle": trabajos.YA_HABLADO})
    with pytest.raises(ErrorPerfil) as e:
        remoto.interpretar("enviar_dm", {"error": "cerrado", "detalle": trabajos.YA_HABLADO})
    assert e.value.codigo == "perfil/ya_hablado" and e.value.clase == "destinatario_restringido"


def test_g2_la_cuenta_de_prueba_puede_probar_varias_veces(base, falso, canal):  # noqa: F811
    clave = "modo_prueba" if canal is PAGINA else "perfil_modo_prueba"
    config.guardar(base, clave, True)
    config.guardar(base, clave.replace("modo_prueba", "usuarios_prueba"), ["psid-777", "777"])
    _completo(base, falso, meter(base, canal, 1), canal)
    _completo(base, falso, _en_otra_publicacion(base, canal, 2), canal, AHORA + timedelta(minutes=5))
    assert falso.pasos.count("dm") == 2


# ---------------------------------------------------------------- G9: «escríbeme tú» si el DM primero no salió


def test_g9_dm_primero_fallido_la_publica_pide_que_escriba(base, falso, canal, dm_primero):  # noqa: F811
    cid = meter(base, canal, 1)
    falso.poner("enviar_dm_comentario", ErrorRed("no salió", quiza_enviado=False),
                ErrorRed("no salió", quiza_enviado=False))
    uno(base, falso, cid, canal)
    uno(base, falso, cid, canal, AHORA + timedelta(minutes=5))
    assert uno(base, falso, cid, canal, AHORA + timedelta(minutes=5, seconds=25)) == "fallido"
    pila = textos.nombre_de_pila(fila(base, cid)["nombre"])
    assert falso.de("responder_comentario")[0][1] == textos.rellenar(SIN_DM, pila, None, "Salvaje")


def test_g9_sin_ese_texto_activo_sale_la_respuesta_normal(base, falso, canal, dm_primero):  # noqa: F811
    with base:
        base.execute("UPDATE textos SET activo = 0 WHERE tipo = 'respuesta_sin_dm'")
    cid = meter(base, canal, 1)
    falso.poner("enviar_dm_comentario", ErrorRed("no", quiza_enviado=False), ErrorRed("no", quiza_enviado=False))
    uno(base, falso, cid, canal)
    uno(base, falso, cid, canal, AHORA + timedelta(minutes=5))
    uno(base, falso, cid, canal, AHORA + timedelta(minutes=5, seconds=25))
    pila = textos.nombre_de_pila(fila(base, cid)["nombre"])
    assert falso.de("responder_comentario")[0][1] in [textos.rellenar(t, pila, None, "Salvaje")
                                                      for t in textos.TEXTOS_DE_FABRICA["respuesta"]]


def test_g9_con_el_dm_bien_la_publica_es_la_normal(base, falso, canal, dm_primero):  # noqa: F811
    cid = meter(base, canal, 1)
    _completo(base, falso, cid, canal)
    assert "Escríbeme" not in falso.de("responder_comentario")[0][1]


# ---------------------------------------------------------------- G5: la cuenta ya respondió a mano


def test_g5_pagina_que_ya_respondio_a_mano_ni_publica_ni_dm(base):  # noqa: F811
    f = Falso(PAGE_ID).poner("pagina_ya_respondio", True)
    cid = meter(base, PAGINA, 1)
    assert uno(base, f, cid, PAGINA) == "saltado" and f.pasos == []
    assert fila(base, cid)["motivo"] == procesar.YA_RESPONDIDO


def test_g5_pagina_si_no_se_puede_saber_se_responde(base):  # noqa: F811
    f = Falso(PAGE_ID).poner("pagina_ya_respondio", ErrorRed("ni idea", quiza_enviado=False))
    assert _completo(base, f, meter(base, PAGINA, 1), PAGINA) == "completado" and f.pasos == ["responder", "dm"]


def _lectura(*comentarios):
    return [{"id": i, "autor_id": autor, "autor_nombre": "X", "texto": "t", "fecha": None, "respuesta_a": padre}
            for i, autor, padre in comentarios]


def test_g5_perfil_la_cuenta_ya_respondio_a_mano(conn):
    config.guardar(conn, "perfil_cuenta_id", "100200300")
    cid = meter_perfil(conn, 1)
    otro = meter_perfil(conn, 2, persona="888")
    detector.guardar_comentarios(conn, POST_PERFIL, _lectura(("9001", "100200300", "1"), ("9002", "555", "2")), AHORA)
    c = conn.execute("SELECT estado, motivo FROM comentarios WHERE id = ?", (cid,)).fetchone()
    assert (c["estado"], c["motivo"]) == ("saltado", "ya_respondido")
    assert conn.execute("SELECT estado FROM comentarios WHERE id = ?", (otro,)).fetchone()[0] == "pendiente"


def test_g5_perfil_la_respuesta_del_propio_bot_no_salta_el_comentario(conn):
    """El bot ya publicó su respuesta (falta el DM): verla en la lectura no puede cancelar el DM."""
    config.guardar(conn, "perfil_cuenta_id", "100200300")
    cid = meter_perfil(conn, 1, estado="publica_enviada")
    aire = meter_perfil(conn, 2, persona="888", motivo="publica_incierta")
    detector.guardar_comentarios(conn, POST_PERFIL, _lectura(("9001", "100200300", "1"), ("9002", "100200300", "2")),
                                 AHORA)
    estados = [conn.execute("SELECT estado FROM comentarios WHERE id = ?", (x,)).fetchone()[0] for x in (cid, aire)]
    assert estados == ["publica_enviada", "pendiente"]


# ---------------------------------------------------------------- G6: chats que el equipo lleva a mano


def _chat(numero, mensajes):
    return {"numero": numero, "nombre": f"Persona {numero}", "solicitud": False,
            "mensajes": [{"firma": f, "propio": p, "texto": t} for f, p, t in mensajes],
            "firma_ultima": mensajes[-1][0]}


@pytest.fixture
def con_bandeja(conn, monkeypatch):
    from bot import alertas

    monkeypatch.setattr(alertas, "_enviar", lambda asunto, cuerpo, dest, adjunto=None: True)
    textos.sembrar(conn)
    config.guardar(conn, "perfil_modo_prueba", False)
    with conn:
        conn.execute("INSERT INTO contactos (user_id, usuario, plataforma) VALUES ('perfil:777', 'Ana', ?)",
                     (PERFIL.plataforma,))
    return conn


def test_g6_es_del_bot_reconoce_sus_textos_y_no_los_del_equipo(con_bandeja):
    dm = textos.rellenar(textos.TEXTOS_DE_FABRICA["dm"][0], "Ana", "https://salvaje.com/info?utm_content=perfil-5")
    assert textos.es_del_bot(con_bandeja, dm) and textos.es_del_bot(con_bandeja, dm.replace("👋", "").upper())
    assert textos.es_del_bot(con_bandeja, textos.TEXTOS_DE_FABRICA["confirmar_numero"][0])
    for a_mano in ("ahuevo salvaje! ya viste el entrenamiento?", "Chingon! ahora atento a tu WhatsApp", "", None):
        assert not textos.es_del_bot(con_bandeja, a_mano)


def test_g6_si_el_equipo_escribe_a_mano_el_bot_no_contesta_pero_apunta_el_telefono(con_bandeja):
    conn = con_bandeja
    bandeja.guardar(conn, {"chats": [_chat("777", [("f1", True, "ahuevo salvaje! ya viste el entrenamiento?"),
                                                   ("f2", False, "si, me interesa"),
                                                   ("f3", False, "mi cel 801 555 1234")])]}, AHORA)
    assert conn.execute("SELECT resultado FROM contactos WHERE user_id = 'perfil:777'").fetchone()[0] == "a_mano"
    procesar.procesar_mensajes(conn, None, AHORA, canal=PERFIL)
    lead = conn.execute("SELECT telefono, confirmacion FROM leads").fetchone()
    assert lead["telefono"] == "8015551234" and lead["confirmacion"] is None  # lead sí; confirmación del bot, no
    assert conn.execute("SELECT resultado FROM contactos WHERE user_id = 'perfil:777'").fetchone()[0] == "a_mano"


def test_g6_si_lo_ultimo_nuestro_es_del_bot_todo_sigue_igual(con_bandeja):
    conn = con_bandeja
    dm = textos.rellenar(textos.TEXTOS_DE_FABRICA["dm"][1], "Ana", "https://salvaje.com/info")
    bandeja.guardar(conn, {"chats": [_chat("777", [("f1", True, "hola a mano de hace meses"), ("f2", True, dm),
                                                   ("f3", False, "mi cel 801 555 1234")])]}, AHORA)
    procesar.procesar_mensajes(conn, None, AHORA, canal=PERFIL)
    assert conn.execute("SELECT confirmacion FROM leads").fetchone()[0] == "pendiente"


# ---------------------------------------------------------------- G7: lo más nuevo, primero


def test_g7_la_cola_va_del_comentario_mas_nuevo_al_mas_viejo(base, falso, canal):  # noqa: F811
    if canal is PAGINA:
        viejo = meter_comentario(base, "c1", "Uno", hace_min=60, user_id="psid-1")
        nuevo = meter_comentario(base, "c2", "Dos", hace_min=5, user_id="psid-2")
    else:
        viejo = meter_perfil(base, 1, persona="1", recibido_en="2026-11-24T17:00:00+00:00")
        nuevo = meter_perfil(base, 2, persona="2", recibido_en="2026-11-24T17:55:00+00:00")
    procesar.procesar_lote(base, falso, AHORA, random.Random(1), maximo=1, canal=canal)
    assert fila(base, nuevo)["estado"] != "pendiente" and fila(base, viejo)["estado"] == "pendiente"


# ---------------------------------------------------------------- G8: «comentas demasiado rápido» → solo las públicas


def test_g8_el_vigia_distingue_comentar_rapido_de_ir_rapido():
    def clase(frase):
        return vigia.analizar(f'<div role="alert">{frase}</div>', "https://www.facebook.com/5")[0]

    assert clase("Estás comentando demasiado rápido") == "comenta_rapido"
    assert clase("You're commenting too fast") == "comenta_rapido"
    assert clase("Estás yendo demasiado rápido") == "demasiado_rapido"
    assert "comenta_rapido" in trabajos.CLASES_PARADA and "comenta_rapido" in trabajos_agente.CLASES_PARADA


def test_g8_se_paran_solo_las_publicas_una_hora_y_el_dm_va_primero(base, falso, canal, correos):  # noqa: F811
    falso.poner("responder_comentario", ParadaCanal("comenta_rapido", True, "comentas demasiado rápido"),
                {"id": "r"})
    cid = meter(base, canal, 1)
    assert uno(base, falso, cid, canal) == "pendiente"  # no lanza: el canal no se para
    hasta = procesar.publicas_frenadas(base, AHORA, canal)
    assert hasta == AHORA + timedelta(hours=1) and len(correos) == 1
    assert base.execute("SELECT COUNT(*) FROM eventos WHERE tipo = 'publicas_frenadas'").fetchone()[0] == 1
    # durante la hora: el DM sale primero y la pública espera a que acabe el freno
    assert uno(base, falso, cid, canal, AHORA + timedelta(minutes=1)) == "dm_enviado"
    assert uno(base, falso, cid, canal, AHORA + timedelta(minutes=2)) == "dm_enviado"
    assert falso.pasos == ["responder", "dm"]
    assert uno(base, falso, cid, canal, hasta + timedelta(seconds=1)) == "completado"
    assert falso.pasos == ["responder", "dm", "responder"] and fila(base, cid)["publica_en"] is not None


def test_g8_con_el_dm_ya_hecho_la_publica_espera_la_hora(base, falso, canal, dm_primero):  # noqa: F811
    falso.poner("responder_comentario", ParadaCanal("comenta_rapido", True, "rápido"), {"id": "r"})
    cid = meter(base, canal, 1)
    uno(base, falso, cid, canal)
    assert uno(base, falso, cid, canal, AHORA + timedelta(seconds=25)) == "dm_enviado"
    assert uno(base, falso, cid, canal, AHORA + timedelta(minutes=30)) == "dm_enviado" and len(falso.pasos) == 2
    assert uno(base, falso, cid, canal, AHORA + timedelta(minutes=61)) == "completado"


def test_g8_el_freno_del_perfil_no_para_el_perfil_entero(base, correos):  # noqa: F811
    modo = freno_perfil.aplicar(base, ParadaCanal("comenta_rapido", True, "rápido"), AHORA, "trabajo responder")
    assert modo == "publicas_frenadas" and procesar.publicas_frenadas(base, AHORA, PERFIL) is not None
    assert base.execute("SELECT modo FROM estado_bot WHERE id = 2").fetchone()[0] == "activo"


# ---------------------------------------------------------------- G3: tras una pausa larga, preguntar


def _accion_hace(conn, canal, horas):  # noqa: F811
    with conn:
        conn.execute("INSERT INTO acciones (tipo, resultado, hecho_en, plataforma) VALUES ('dm', 'ok', ?, ?)",
                     ((AHORA - timedelta(hours=horas)).isoformat(timespec="seconds"), canal.plataforma))


def _viejo_y_nuevo(conn, canal):  # noqa: F811
    if canal is PAGINA:
        return (meter_comentario(conn, "c1", "Uno", hace_min=60 * 30, user_id="psid-1"),
                meter_comentario(conn, "c2", "Dos", hace_min=60 * 3, user_id="psid-2"))
    return (meter_perfil(conn, 1, persona="1", recibido_en="2026-11-23T12:00:00+00:00"),
            meter_perfil(conn, 2, persona="2", recibido_en="2026-11-24T15:00:00+00:00"))


def test_g3_sin_pausa_larga_no_se_pregunta(base, canal):  # noqa: F811
    _accion_hace(base, canal, 10)
    _viejo_y_nuevo(base, canal)
    assert pausa_larga.revisar(base, AHORA, canal) is None and pausa_larga.pendiente(base, canal) is None


def test_g3_pausa_larga_sin_nada_viejo_no_se_pregunta(base, canal):  # noqa: F811
    _accion_hace(base, canal, 60)
    meter(base, canal, 1)  # comentado hace 10 min
    assert pausa_larga.revisar(base, AHORA, canal) is None


def test_g3_tras_la_pausa_solo_lo_nuevo_hasta_que_alguien_elija(base, falso, canal):  # noqa: F811
    _accion_hace(base, canal, 60)
    viejo, medio = _viejo_y_nuevo(base, canal)
    assert procesar.procesar_lote(base, falso, AHORA, random.Random(1), canal=canal) == 0 and falso.pasos == []
    assert pausa_larga.pendiente(base, canal) == AHORA
    assert base.execute("SELECT COUNT(*) FROM eventos WHERE tipo = 'pausa_larga'").fetchone()[0] == 1
    despues = AHORA + timedelta(minutes=10)
    if canal is PAGINA:
        nuevo = meter_comentario(base, "c3", "Tres", hace_min=-5, user_id="psid-3")
    else:
        nuevo = meter_perfil(base, 3, persona="3", recibido_en="2026-11-24T18:05:00+00:00")
    procesar.procesar_lote(base, falso, despues, random.Random(1), canal=canal)
    assert fila(base, nuevo)["estado"] != "pendiente"
    assert fila(base, viejo)["estado"] == fila(base, medio)["estado"] == "pendiente"


def test_g3_al_elegir_se_descarta_lo_mas_viejo_y_lo_demas_vuelve_a_la_cola(base, falso, canal):  # noqa: F811
    _accion_hace(base, canal, 60)
    viejo, medio = _viejo_y_nuevo(base, canal)
    assert pausa_larga.revisar(base, AHORA, canal) == AHORA
    n = pausa_larga.acumulados(base, AHORA, canal)
    assert (n["todos"], n["24h"], n["48h"]) == (2, 1, 2)
    assert pausa_larga.elegir(base, "24h", AHORA, canal) == 1 and pausa_larga.pendiente(base, canal) is None
    v = fila(base, viejo)
    assert (v["estado"], v["motivo"]) == ("saltado", "pausa_larga") and fila(base, medio)["estado"] == "pendiente"
    procesar.procesar_lote(base, falso, AHORA, random.Random(1), canal=canal)
    assert fila(base, medio)["estado"] != "pendiente"
    assert pausa_larga.elegir(base, "24h", AHORA, canal) == -1  # sin pregunta pendiente no hace nada


def test_g3_lo_que_esta_a_medias_se_termina_siempre(base, falso, canal):  # noqa: F811
    cid = meter(base, canal, 9, persona="9")
    uno(base, falso, cid, canal)  # la pública ya salió; falta el DM
    with base:
        base.execute("UPDATE acciones SET hecho_en = ?", ((AHORA - timedelta(hours=60)).isoformat(timespec="seconds"),))
    _viejo_y_nuevo(base, canal)
    procesar.procesar_lote(base, falso, AHORA + timedelta(seconds=25), random.Random(1), canal=canal)
    assert pausa_larga.pendiente(base, canal) is not None and fila(base, cid)["estado"] == "completado"
    assert pausa_larga.elegir(base, "24h", AHORA + timedelta(minutes=1), canal) == 1
    assert fila(base, cid)["estado"] == "completado"


def test_g3_el_panel_pregunta_y_guarda_la_respuesta(conn, cliente_admin):  # noqa: F811
    _accion_hace(conn, PAGINA, 60)
    with conn:
        conn.execute("INSERT INTO publicaciones (id, primera_vez) VALUES ('p_1', '2026-01-01T00:00:00+00:00')")
        conn.execute("INSERT INTO comentarios (id, post_id, user_id, nombre, comentado_en, recibido_en, actualizado_en)"
                     " VALUES ('viejo', 'p_1', 'u1', 'Uno', '2020-01-01T00:00:00+00:00', '2020-01-01T00:00:00+00:00', "
                     "'2020-01-01T00:00:00+00:00')")
    from panel import app as panel_app

    assert pausa_larga.revisar(conn, panel_app.ahora(), PAGINA) is not None
    html = cliente_admin.get("/").text
    assert 'id="pausa-larga-pagina"' in html and 'value="24h"' in html and 'value="7d"' in html
    r = cliente_admin.post("/pausa-larga", data={"canal": "pagina", "opcion": "48h", "volver": "/"},
                           follow_redirects=False)
    assert r.status_code == 303 and pausa_larga.pendiente(conn, PAGINA) is None
    assert conn.execute("SELECT estado, motivo FROM comentarios WHERE id = 'viejo'").fetchone()[:] == ("saltado",
                                                                                                     "pausa_larga")
    assert 'id="pausa-larga-pagina"' not in cliente_admin.get("/").text
