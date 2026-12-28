"""Enlace tiros -> partida de la app, con una API simulada."""
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import servicio  # noqa: E402
from contacto import Contacto  # noqa: E402
from tiros import EstadoMesa, Evento  # noqa: E402


class App:
    """API mínima de la app: una partida (o ninguna) y sus turnos."""

    def __init__(self):
        self.partida, self.turnos, self.tiros = None, [], []
        self.camara = {"automatico": True, "desde": None, "seguir": None}

    def crear(self, hace_s: float, turnos: int = 0, modalidad: str = "bola8"):
        fecha = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=hace_s)
        self.partida = {"id": 7, "estado": "en_curso", "fecha": fecha.isoformat(), "modalidad": modalidad,
                        "siguiente_jugador_id": 1, "bola_en_mano": False}
        self.turnos = [["a mano"]] * turnos

    def __call__(self, metodo, ruta, datos=None):
        if ruta == "/camara/latido":
            return self.camara
        if ruta == "/faltas":
            return [{"id": 2, "nombre": "No toca objetivo legal"}]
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


def tiro(metidas, hace_s=0.0, saque=False):
    t = time.monotonic() - hace_s
    return Evento("tiro", t - 5, t, metidas=metidas, movidas=[0], aparecidas=[], saque=saque)


def test_partida_creada_antes_del_saque(app):
    e = servicio.Enlace()
    app.crear(hace_s=60)
    servicio.registrar(servicio.Visto(tiro([], 5, saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3])), e)
    assert app.turnos == [[], [3]]


@pytest.mark.parametrize("en_mano, metidas, d, movidas, apuntado", [
    (True, [0], None, [], False),             # la vuelven a coger
    (True, [], (340, 300), [0], False),       # la empujan 5 cm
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


def test_bola_9_no_se_registra(app):
    e = servicio.Enlace()
    app.crear(hace_s=10, modalidad="bola9")
    servicio.registrar(servicio.Visto(tiro([], saque=True)), e)
    servicio.registrar(servicio.Visto(tiro([3])), e)
    assert app.turnos == []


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


def _ev(metidas, en_mesa):
    e = tiro(metidas)
    e.antes = EstadoMesa(t=0, bolas={n: (0.0, 0.0) for n in en_mesa}, triangulo=False)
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


def test_la_falta_de_contacto_se_envia_a_la_app(app, monkeypatch):
    enviados = []
    monkeypatch.setattr(servicio, "_api", lambda m, r, d=None: (enviados.append(d) if m == "POST" and r.endswith("/turnos") else None) or app(m, r, d))
    monkeypatch.setattr(servicio, "_faltas", {})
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
    return servicio.Visto(ev, None, f, 1.5, 6.0)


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
    r = servicio.Registrador(_Lector())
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
