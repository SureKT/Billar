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
        self.partida, self.turnos = None, []

    def crear(self, hace_s: float, turnos: int = 0, modalidad: str = "bola8"):
        fecha = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=hace_s)
        self.partida = {"id": 7, "estado": "en_curso", "fecha": fecha.isoformat(), "modalidad": modalidad,
                        "siguiente_jugador_id": 1, "bola_en_mano": False}
        self.turnos = [["a mano"]] * turnos

    def __call__(self, metodo, ruta, datos=None):
        if ruta == "/faltas":
            return [{"id": 2, "nombre": "No toca objetivo legal"}]
        if ruta == "/partidas":
            return [self.partida] if self.partida else []
        if metodo == "POST":
            self.turnos.append(datos["bolas_metidas"])
            self.partida["siguiente_jugador_id"] = 3 - self.partida["siguiente_jugador_id"]
            return {"numero": len(self.turnos)}
        return self.turnos


@pytest.fixture
def app(monkeypatch):
    a = App()
    monkeypatch.setattr(servicio, "_api", a)
    monkeypatch.setattr(servicio, "REGISTRAR", True)
    return a


def tiro(metidas, hace_s=0.0, saque=False):
    t = time.monotonic() - hace_s
    return Evento("tiro", t - 5, t, metidas=metidas, movidas=[0], aparecidas=[], saque=saque)


def test_partida_creada_antes_del_saque(app):
    e = servicio.Enlace()
    app.crear(hace_s=60)
    servicio.registrar(tiro([], 5, saque=True), e)
    servicio.registrar(tiro([3]), e)
    assert app.turnos == [[], [3]]


def test_partida_creada_despues_del_saque_recupera_los_tiros(app):
    e = servicio.Enlace()
    servicio.registrar(tiro([], 40, saque=True), e)
    servicio.registrar(tiro([3], 20), e)
    assert app.turnos == []
    app.crear(hace_s=5)
    servicio.enlazar(e)
    servicio.registrar(tiro([5]), e)
    assert app.turnos == [[], [3], [5]]


def test_no_duplica_los_turnos_ya_apuntados_a_mano(app):
    e = servicio.Enlace()
    servicio.registrar(tiro([], 40, saque=True), e)
    servicio.registrar(tiro([3], 20), e)
    app.crear(hace_s=30, turnos=1)
    servicio.enlazar(e)
    assert app.turnos == [["a mano"], [3]]


def test_partida_vieja_sin_cerrar_no_se_toca(app):
    e = servicio.Enlace()
    app.crear(hace_s=3600, turnos=4)
    servicio.registrar(tiro([], saque=True), e)
    servicio.registrar(tiro([3]), e)
    assert len(app.turnos) == 4


def test_partida_jugada_sin_app_no_pasa_a_la_siguiente(app):
    e = servicio.Enlace()
    servicio.registrar(tiro([], 90, saque=True), e)
    servicio.registrar(tiro([8], 60), e)
    app.crear(hace_s=1)
    servicio.registrar(tiro([3]), e)
    assert app.turnos == []


def test_bola_9_no_se_registra(app):
    e = servicio.Enlace()
    app.crear(hace_s=10, modalidad="bola9")
    servicio.registrar(tiro([], saque=True), e)
    servicio.registrar(tiro([3]), e)
    assert app.turnos == []


def test_partida_creada_tarde(app):
    """Con solo el saque pendiente se admite tarde; con más tiros ya jugados, no."""
    e = servicio.Enlace()
    servicio.registrar(tiro([0, 10], 700, saque=True), e)
    app.crear(hace_s=1)
    servicio.registrar(tiro([13]), e)
    assert app.turnos == []              # ya hay dos tiros: no se sabe si es esta partida
    e = servicio.Enlace()
    app.partida = None
    servicio.registrar(tiro([0, 10], 700, saque=True), e)
    app.crear(hace_s=1)
    servicio.enlazar(e)
    servicio.registrar(tiro([13]), e)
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
    monkeypatch.setattr(servicio, "_api", lambda m, r, d=None: (enviados.append(d) if m == "POST" else None) or app(m, r, d))
    monkeypatch.setattr(servicio, "_faltas", {})
    e = servicio.Enlace()
    app.crear(hace_s=60)
    app.partida.update(equipo1_jugadores=[1], equipo2_jugadores=[2], equipo1_grupo="lisas", equipo2_grupo="rayadas")
    servicio.registrar(tiro([], 5, saque=True), e)
    servicio.registrar(_ev([4], {0, 4, 8, 15}), e, Contacto(4, True))   # tira el jugador 2 (rayadas)
    assert enviados[-1]["falta_ids"] == [2] and enviados[-1]["falta_id"] == 2
    assert enviados[0]["falta_ids"] == []
