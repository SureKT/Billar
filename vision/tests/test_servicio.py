"""Enlace tiros -> partida de la app, con una API simulada."""
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import servicio  # noqa: E402
from bolas import Bola  # noqa: E402
from contacto import Contacto  # noqa: E402
from tiros import EstadoMesa, Evento  # noqa: E402


class App:
    """API mínima de la app: una partida (o ninguna) y sus turnos."""

    def __init__(self):
        self.partida, self.turnos, self.tiros = None, [], []
        self.camara = {"automatico": True, "desde": None, "seguir": None}
        self.objetivo = 1       # bola 9: la más baja según la app

    def crear(self, hace_s: float, turnos: int = 0, modalidad: str = "bola8"):
        fecha = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=hace_s)
        self.partida = {"id": 7, "estado": "en_curso", "fecha": fecha.isoformat(), "modalidad": modalidad,
                        "siguiente_jugador_id": 1, "bola_en_mano": False}
        self.turnos = [["a mano"]] * turnos

    def __call__(self, metodo, ruta, datos=None):
        if ruta == "/camara/latido":
            return self.camara
        if ruta == "/faltas":
            return [{"id": 2, "nombre": "No toca objetivo legal"}, {"id": 3, "nombre": "Falta de banda"}]
        if ruta.endswith("/estado"):
            return {"bola_objetivo": self.objetivo}
        if ruta == "/partidas/7":
            return self.partida
        if ruta == "/partidas":
            return [self.partida] if self.partida else []
        if metodo == "POST" and ruta.endswith("/tiros"):
            self.tiros.append(datos)
            return {"id": len(self.tiros)}
        if metodo == "POST":
            self.turnos.append(datos["bolas_metidas"])
            self.partida["siguiente_jugador_id"] = 3 - self.partida["siguiente_jugador_id"]
            return {"id": 100 + len(self.turnos), "numero": len(self.turnos)}
        return self.turnos


_Enlace = servicio.Enlace


def _enlace(**mando):
    e = _Enlace()
    e.mando = servicio.Mando(**mando)
    return e


@pytest.fixture
def app(monkeypatch):
    a = App()
    monkeypatch.setattr(servicio, "_api", a)
    monkeypatch.setattr(servicio, "Enlace", lambda: _enlace(automatico=True))
    yield a
    _espera_video()   # nada en segundo plano cuando se quite la API simulada


def tiro(metidas, hace_s=0.0, saque=False, modalidad="bola8"):
    t = time.monotonic() - hace_s
    return Evento("tiro", t - 5, t, metidas=metidas, movidas=[0], aparecidas=[], saque=saque, modalidad=modalidad)


def test_partida_creada_antes_del_saque(app):
    e = servicio.Enlace()
    app.crear(hace_s=60)
    servicio.registrar(servicio.Visto(tiro([], 5, saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3])), e)
    assert app.turnos == [[], [3]]


@pytest.mark.parametrize("en_mano, metidas, d, movidas, apuntado", [
    (True, [0], None, [], False),             # la vuelven a coger
    (True, [], (340, 300), [0], False),       # la empujan 5 cm
    (True, [], (338, 434), [0], False),       # la cogen y la dejan 20 cm más allá (29-12)
    (True, [], (300, 900), [0], True),        # tira y no toca nada
    (True, [0], None, [4], True),             # tira y se le va dentro
    (False, [0], None, [], True),             # blanca dentro sin tocar nada (26-12)
])
def test_recolocar_la_blanca_con_bola_en_mano_no_es_un_turno(app, subidos, en_mano, metidas, d, movidas, apuntado):
    e = servicio.Enlace()
    app.crear(hace_s=60)
    servicio.registrar(servicio.Visto(tiro([], 5, saque=True)), e)
    app.partida["bola_en_mano"] = en_mano
    ev = tiro(metidas)
    ev.movidas = movidas
    ev.antes = EstadoMesa(t=0, bolas={0: (300, 300)})
    ev.despues = EstadoMesa(t=5, bolas={0: d} if d else {})
    hecho = servicio.registrar(servicio.Visto(ev), e)
    _espera_video()
    assert (hecho["accion"] == "registrado") == apuntado
    assert len(app.turnos) == len(app.tiros) == (2 if apuntado else 1)


def test_partida_creada_despues_del_saque_recupera_los_tiros(app):
    e = servicio.Enlace()
    servicio.registrar(servicio.Visto(tiro([], 40, saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3], 20)), e)
    assert app.turnos == []
    app.crear(hace_s=5)
    servicio.enlazar(e)
    servicio.registrar(servicio.Visto(tiro([5])), e)
    assert app.turnos == [[], [3], [5]]


def test_no_duplica_los_turnos_ya_apuntados_a_mano(app):
    e = servicio.Enlace()
    servicio.registrar(servicio.Visto(tiro([], 40, saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3], 20)), e)
    app.crear(hace_s=30, turnos=1)
    servicio.enlazar(e)
    assert app.turnos == [["a mano"], [3]]


def test_partida_vieja_sin_cerrar_no_se_toca(app):
    e = servicio.Enlace()
    app.crear(hace_s=3600, turnos=4)
    servicio.registrar(servicio.Visto(tiro([], saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3])), e)
    assert len(app.turnos) == 4


def test_partida_jugada_sin_app_no_pasa_a_la_siguiente(app):
    e = servicio.Enlace()
    servicio.registrar(servicio.Visto(tiro([], 90, saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([8], 60)), e)
    app.crear(hace_s=1)
    servicio.registrar(servicio.Visto(tiro([3])), e)
    assert app.turnos == []


def test_la_partida_tiene_que_ser_de_lo_que_se_ha_montado(app):
    e = servicio.Enlace()
    app.crear(hace_s=10, modalidad="bola9")
    servicio.registrar(servicio.Visto(tiro([], saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3])), e)
    assert app.turnos == []
    app.crear(hace_s=1)                     # se dan cuenta y crean la buena: no se pierde nada
    servicio.enlazar(e)
    assert app.turnos == [[], [3]]


def _nueve(app, *tiros):
    e = servicio.Enlace()
    app.crear(hace_s=10, modalidad="bola9")
    for v in (servicio.Visto(tiro([], 9, saque=True, modalidad="bola9")), *tiros):
        servicio.registrar(v, e)
    return e


def test_bola_9_vuelve_la_9_si_la_app_dice_que_se_sigue(app):
    e = _nueve(app, servicio.Visto(tiro([9], modalidad="bola9")))
    assert app.turnos == [[], [9]]
    app.partida["estado"] = "finalizada"
    assert not servicio.vuelve_la_nueve(e)
    app.partida["estado"] = "en_curso"        # le han añadido una falta
    assert servicio.vuelve_la_nueve(e) and not servicio.vuelve_la_nueve(e)


def test_bola_9_no_se_pregunta_sin_fin_por_una_partida_acabada(app, monkeypatch):
    import urllib.error
    e = _nueve(app, servicio.Visto(tiro([9], modalidad="bola9")))
    e.nueve_dentro -= servicio.NUEVE_ESPERA_S + 1
    assert not servicio.vuelve_la_nueve(e) and e.nueve_dentro is None
    e = _nueve(app, servicio.Visto(tiro([9], modalidad="bola9")))

    def borrada(metodo, ruta, datos=None):
        raise urllib.error.HTTPError(ruta, 404, "no existe", None, None)
    monkeypatch.setattr(servicio, "_api", borrada)
    assert not servicio.vuelve_la_nueve(e) and e.nueve_dentro is None


def test_bola_9_apuntada_a_mano_no_vuelve_antes_de_tiempo(app):
    e = _nueve(app)
    e.mando.automatico = False
    servicio.registrar(servicio.Visto(tiro([9], modalidad="bola9")), e)
    assert not servicio.vuelve_la_nueve(e)    # en curso, pero es que aún no lo han apuntado


def test_partida_creada_tarde(app):
    """Con solo el saque pendiente se admite tarde; con más tiros ya jugados, no."""
    e = servicio.Enlace()
    servicio.registrar(servicio.Visto(tiro([0, 10], 700, saque=True)), e)
    app.crear(hace_s=1)
    servicio.registrar(servicio.Visto(tiro([13])), e)
    assert app.turnos == []              # ya hay dos tiros: no se sabe si es esta partida
    e = servicio.Enlace()
    app.partida = None
    servicio.registrar(servicio.Visto(tiro([0, 10], 700, saque=True)), e)
    app.crear(hace_s=1)
    servicio.enlazar(e)
    servicio.registrar(servicio.Visto(tiro([13])), e)
    assert app.turnos == [[0, 10], [13]]


def _ev(metidas, en_mesa, modalidad="bola8"):
    e = tiro(metidas, modalidad=modalidad)
    e.antes = EstadoMesa(t=0, bolas={n: (0.0, 0.0) for n in en_mesa})
    return e


@pytest.mark.parametrize("primera, segura, grupo, metidas, en_mesa, ilegal", [
    (4, True, "rayadas", [4], {0, 4, 8, 15}, True),          # partida 106, turno 27
    (15, False, "lisas", [15], {0, 4, 8, 15}, False),        # dudosa: no se marca
    (9, True, "rayadas", [1], {0, 1, 8, 9}, False),          # partida 103, turno 13: mete la rival, sin falta
    (8, True, "lisas", [], {0, 8, 15}, False),               # sin bolas propias: a la 8
    (8, True, "lisas", [], {0, 3, 8}, True),
    (3, True, None, [], {0, 3, 8, 9}, False),                # mesa abierta
    (8, True, None, [], {0, 3, 8, 9}, True),
    (None, True, "lisas", [], {0, 3, 8}, True),              # no toca nada
    (None, False, "lisas", [], {0, 3, 8}, False),
    (3, True, "rayadas", [8], {0, 3, 8, 9}, False),          # con la 8 dentro decide la app
])
def test_objetivo_ilegal(primera, segura, grupo, metidas, en_mesa, ilegal):
    assert servicio.objetivo_ilegal(_ev(metidas, en_mesa), Contacto(primera, segura), grupo) is ilegal


def test_el_zoom_del_autoenfoque_no_mueve_bolas():
    """29-12-2026, partida 110, turno 5: seis bolas quietas parecían movidas 3-5 px."""
    antes = {0: (367, 546), 5: (446, 682), 4: (248, 1201), 6: (279, 154), 7: (76, 1281), 10: (137, 87),
             12: (121, 930), 14: (187, 1184), 8: (380, 936), 2: (500, 700)}
    ev = tiro([])
    ev.antes = EstadoMesa(t=0, bolas=antes)
    zoom = {n: (380 + (x - 380) * 1.006, 733 + (y - 733) * 1.006) for n, (x, y) in antes.items()}
    ev.despues = EstadoMesa(t=5, bolas=zoom | {0: (522, 700), 5: (635, 1163), 2: (505, 700)})
    assert servicio._cambian(ev) == {0, 2, 5}       # la 2, rozada 5 px, sí se ha movido
    ev.despues = EstadoMesa(t=5, bolas={0: (522, 700), 5: (635, 1163), 8: (380, 936)})
    assert servicio._cambian(ev) == {0, 5}          # con pocas bolas quietas no se ajusta nada


def test_con_la_senal_cortada_no_se_inventa_falta_de_banda(monkeypatch):
    monkeypatch.setattr(servicio, "detectar_bolas", lambda img: [Bola(380, 700), Bola(380, 400)])
    monkeypatch.setattr(servicio.cv2, "imdecode", lambda jpg, modo: jpg)
    mesa = type("M", (), {"rectificar": staticmethod(lambda img: img)})
    ev = tiro([])
    ev.antes = ev.despues = EstadoMesa(t=0, bolas={0: (380, 700), 3: (380, 400)})
    tramo = [(ev.t_inicio + k / 30, None) for k in range(-30, 90)]
    assert servicio.mirar_banda(ev, None, tramo, mesa).llega is False
    assert servicio.mirar_banda(ev, None, tramo[:50] + tramo[65:], mesa).llega is None


@pytest.mark.parametrize("primera, segura, metidas, en_mesa, app_dice, ilegal", [
    (3, True, [], {0, 3, 5, 9}, 3, False),
    (5, True, [], {0, 3, 5, 9}, 3, True),
    (5, True, [9], {0, 3, 5, 9}, 3, True),         # la 9 con falta: la app la devuelve a la mesa
    (5, False, [], {0, 3, 5, 9}, 3, False),
    (None, True, [], {0, 3, 5, 9}, 3, True),
    (5, True, [], {0, 3, 5, 9}, 5, False),         # la app da por metida la 3: no se sabe quién acierta
    (5, True, [], {0, 5, 9}, 3, False),            # la 3 no se ve
])
def test_objetivo_ilegal_en_bola_9(primera, segura, metidas, en_mesa, app_dice, ilegal):
    ev = _ev(metidas, en_mesa, "bola9")
    assert servicio.objetivo_ilegal(ev, Contacto(primera, segura), None, app_dice) is ilegal


@pytest.fixture
def enviados(app, monkeypatch):
    res = []

    def api(m, r, d=None):
        if m == "POST" and r.endswith("/turnos"):
            res.append(d)
        return app(m, r, d)
    monkeypatch.setattr(servicio, "_api", api)
    monkeypatch.setattr(servicio, "_faltas", {})
    return res


@pytest.mark.parametrize("llega, primera, falta", [(False, 1, 3), (None, 1, None), (True, 1, None), (False, 4, 2)])
def test_la_falta_de_banda_se_envia_a_la_app(app, enviados, llega, primera, falta):
    v = servicio.Visto(_ev([], {0, 1, 4, 9}, "bola9"), Contacto(primera, True), servicio.Banda(llega))
    _nueve(app, v)
    assert enviados[-1]["falta_id"] == falta      # sin tocar bola legal, la banda da igual


def test_la_falta_de_contacto_se_envia_a_la_app(app, enviados):
    e = servicio.Enlace()
    app.crear(hace_s=60)
    app.partida.update(equipo1_jugadores=[1], equipo2_jugadores=[2], equipo1_grupo="lisas", equipo2_grupo="rayadas")
    servicio.registrar(servicio.Visto(tiro([], 5, saque=True)), e)
    servicio.registrar(servicio.Visto(_ev([4], {0, 4, 8, 15}), Contacto(4, True)), e)   # tira el jugador 2 (rayadas)
    assert enviados[-1]["falta_ids"] == [2] and enviados[-1]["falta_id"] == 2
    assert enviados[0]["falta_ids"] == []


def _espera_video():
    servicio._video.submit(lambda: None).result()


def _visto(metidas, hace_s=0.0, saque=False, mp4=b"video"):
    from concurrent.futures import Future
    f = Future()
    f.set_result(mp4) if isinstance(mp4, bytes) else f.set_exception(mp4)
    ev = tiro(metidas, hace_s, saque)
    ev.antes = EstadoMesa(t=0, bolas={0: (380.0, 1467.0), 3: (0.0, 0.0)})
    return servicio.Visto(ev, clip=f, antelacion=1.5, duracion=6.0)


@pytest.fixture
def subidos(monkeypatch):
    s = []
    monkeypatch.setattr(servicio, "subir_clip", lambda i, mp4: s.append((i, mp4)))
    return s


def test_cada_turno_lleva_su_video(app, subidos):
    e = servicio.Enlace()
    app.crear(hace_s=60)
    servicio.registrar(_visto([], 5, saque=True), e)
    servicio.registrar(_visto([3]), e)
    _espera_video()
    assert [t["turno_id"] for t in app.tiros] == [101, 102] and subidos == [(1, b"video"), (2, b"video")]
    assert app.tiros[1]["antes"] == {0: [0.5, 1.0], 3: [0.0, 0.0]}


def test_sin_automatico_guarda_el_video_sin_apuntar_turnos(app, subidos):
    e = _enlace(automatico=False)
    app.crear(hace_s=60)
    servicio.registrar(_visto([], 5, saque=True), e)
    _espera_video()
    assert app.turnos == [] and [t["turno_id"] for t in app.tiros] == [None] and len(subidos) == 1


def test_los_tiros_ya_apuntados_a_mano_tambien_tienen_video(app, subidos):
    e = servicio.Enlace()
    servicio.registrar(_visto([], 40, saque=True), e)
    servicio.registrar(_visto([3], 20), e)
    app.crear(hace_s=30, turnos=1)
    servicio.enlazar(e)
    _espera_video()
    assert [t["turno_id"] for t in app.tiros] == [None, 102] and len(app.turnos) == 2


def test_si_falla_el_video_el_turno_se_apunta_igual(app, subidos):
    e = servicio.Enlace()
    app.crear(hace_s=60)
    servicio.registrar(_visto([], 5, saque=True, mp4=RuntimeError("ffmpeg")), e)
    servicio.registrar(_visto([3]), e)
    _espera_video()
    assert app.turnos == [[], [3]] and subidos == [(2, b"video")]


# ── Interruptor «Automático» ──────────────────────────────────────────────────

def _ahora():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_encenderlo_a_media_partida(app):
    """Lo de antes lo apuntó la persona; desde el cambio, la cámara."""
    e = _enlace(automatico=False)
    app.crear(hace_s=60)
    servicio.registrar(servicio.Visto(tiro([], 30, saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3], 20)), e)
    app.turnos = [["a mano"], ["a mano"]]
    e.mando = servicio.Mando(True, desde=_ahora() - timedelta(seconds=10))
    servicio.registrar(servicio.Visto(tiro([4], 15)), e)      # acabó antes del cambio
    servicio.registrar(servicio.Visto(tiro([5])), e)
    assert app.turnos == [["a mano"], ["a mano"], [5]]


def test_seguir_una_partida_sin_haber_visto_el_saque(app, subidos):
    e = _enlace(automatico=True)
    app.crear(hace_s=600, turnos=5)
    servicio.registrar(servicio.Visto(tiro([1], 20)), e)
    assert len(app.turnos) == 5
    e.mando = servicio.Mando(True, desde=_ahora() - timedelta(seconds=10), seguir=7)
    servicio.seguir(e)
    servicio.registrar(servicio.Visto(tiro([2])), e)
    assert app.turnos[5:] == [[2]]


def test_seguir_no_toca_otra_partida(app):
    e = _enlace(automatico=True, seguir=99)
    app.crear(hace_s=600, turnos=5)
    servicio.seguir(e)
    assert e.partida_id is None


def test_saque_apuntado_a_mano_antes_que_la_camara(app):
    """Partida recién creada y alguien se adelanta: ni se duplica ni se deja de seguir."""
    e = _enlace(automatico=True)
    app.crear(hace_s=60, turnos=1)
    servicio.registrar(servicio.Visto(tiro([], 5, saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3])), e)
    assert app.turnos == [["a mano"], [3]]


class _Lector:
    emitiendo = True


def _evento(registrador, ev):
    registrador._tratar(ev, "juego", None, [])


def test_el_cambio_se_mira_en_cada_tiro(app, monkeypatch, tmp_path):
    monkeypatch.setattr(servicio, "CARPETA", tmp_path)
    monkeypatch.setattr(servicio, "ficha", lambda *a: None)
    r = servicio.Registrador(_Lector(), servicio.SeguidorPartida())
    app.crear(hace_s=60)
    _evento(r, tiro([], 9, saque=True))
    app.camara["automatico"] = False
    _evento(r, tiro([3], 5))
    app.camara.update(automatico=True, desde=(_ahora() - timedelta(seconds=3)).isoformat())
    _evento(r, tiro([4]))
    assert app.turnos == [[], [4]]


def test_app_reiniciandose_no_pierde_el_turno(monkeypatch):
    import io
    import urllib.error
    intentos = []

    def abrir(req, timeout):
        intentos.append(req.method)
        if len(intentos) < 3:
            raise urllib.error.URLError(ConnectionRefusedError())
        return io.BytesIO(b'{"id": 1}')
    monkeypatch.setattr(servicio.urllib.request, "urlopen", abrir)
    monkeypatch.setattr(servicio, "APP_CAIDA_ESPERA_S", 0)
    assert servicio._api("POST", "/partidas/7/turnos", {}) == {"id": 1} and len(intentos) == 3


def test_un_corte_a_medias_no_se_repite(monkeypatch):
    """Pudo llegar a apuntarse: repetirlo duplicaría el turno."""
    import urllib.error
    intentos = []

    def abrir(req, timeout):
        intentos.append(1)
        raise urllib.error.URLError(TimeoutError())
    monkeypatch.setattr(servicio.urllib.request, "urlopen", abrir)
    with pytest.raises(urllib.error.URLError):
        servicio._api("POST", "/partidas/7/turnos", {})
    assert len(intentos) == 1


def test_si_ya_lo_ha_apuntado_alguien_se_guarda_solo_el_video(app, monkeypatch):
    import urllib.error
    e = servicio.Enlace()
    app.crear(hace_s=10)
    servicio.registrar(servicio.Visto(tiro([], saque=True)), e)

    def api(metodo, ruta, datos=None):
        if metodo == "POST" and ruta.endswith("/turnos"):
            raise urllib.error.HTTPError(ruta, 409, "no le toca", None, None)
        return app(metodo, ruta, datos)
    monkeypatch.setattr(servicio, "_api", api)
    assert servicio.registrar(servicio.Visto(tiro([3])), e)["accion"] == "ya apuntado"
    servicio._video.submit(lambda: None).result()
    assert app.turnos == [[]] and app.tiros[-1]["turno_id"] is None
