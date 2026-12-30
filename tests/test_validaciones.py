"""Turnos imposibles, jugadores con historial y turnos que quedan detrás del final."""
import threading

import pytest
from fastapi.testclient import TestClient
from sqlmodel import create_engine

from tests.test_api import _crear_partida, _ids_jugadores, _turno, client_fixture  # noqa: F401
from tests.test_faltas_edicion import editar


def test_turnos_imposibles(client):
    a, b = _ids_jugadores(client)
    otro = client.post("/api/jugadores", json={"nombre": "Cris"}).json()["id"]
    p = _crear_partida(client)["id"]
    assert _turno(client, p, otro, []).status_code == 400          # no juega esta partida
    assert _turno(client, p, b, []).status_code == 409             # no le toca
    assert _turno(client, p, a, [1, 1]).status_code == 400
    assert _turno(client, p, a, [16]).status_code == 400
    t = _turno(client, p, a, [1]).json()
    assert _turno(client, p, a, [1]).status_code == 409            # ya estaba metida
    assert _turno(client, p, a, [0]).status_code == 201            # la blanca puede caer siempre
    r = client.post(f"/api/partidas/{p}/turnos/{t['id']}/editar", json={"bolas_metidas": [1], "jugador_id": otro})
    assert r.status_code == 400
    r = client.post(f"/api/partidas/{p}/turnos/insertar", json={"despues_de_numero": 1, "jugador_id": otro})
    assert r.status_code == 400
    assert _turno(client, _crear_partida(client, "bola9")["id"], a, [12]).status_code == 400


def test_a_la_camara_no_se_le_pierde_un_turno_por_una_bola_confundida(client):
    a, _ = _ids_jugadores(client)
    p = _crear_partida(client)["id"]
    _turno(client, p, a, [1])
    r = client.post(f"/api/partidas/{p}/turnos", json={"jugador_id": a, "bolas_metidas": [1], "camara": True})
    assert r.status_code == 201


def test_dos_turnos_a_la_vez(tmp_path, monkeypatch):
    """Con conexiones de verdad: entra uno y el resto recibe un 409, nunca un 500."""
    from app import database
    from app.main import app
    monkeypatch.setattr(database, "engine", create_engine(
        f"sqlite:///{tmp_path}/t.db", connect_args={"check_same_thread": False}))
    with TestClient(app, raise_server_exceptions=False) as c:
        a, b = (c.post("/api/jugadores", json={"nombre": n}).json()["id"] for n in ("A", "B"))
        p = c.post("/api/partidas", json={"equipo1": {"jugador_ids": [a]}, "equipo2": {"jugador_ids": [b]}}).json()["id"]
        estados = []
        hilos = [threading.Thread(target=lambda: estados.append(_turno(c, p, a, []).status_code)) for _ in range(6)]
        [h.start() for h in hilos]
        [h.join() for h in hilos]
        assert sorted(estados) == [201] + [409] * 5
        assert len(c.get(f"/api/partidas/{p}/turnos").json()) == 1


def test_no_se_borra_a_quien_ya_ha_jugado(client):
    a, _ = _ids_jugadores(client)
    p = _crear_partida(client)["id"]
    _turno(client, p, a, [])
    assert client.delete(f"/api/jugadores/{a}").status_code == 409
    assert client.get(f"/api/partidas/{p}").json()["equipo1_jugadores"] == [a]
    nuevo = client.post("/api/jugadores", json={"nombre": "Nuevo"}).json()["id"]
    assert client.delete(f"/api/jugadores/{nuevo}").status_code == 204


def test_los_turnos_tras_el_final_no_cuentan_y_se_recuperan(client):
    a, b = _ids_jugadores(client)
    p = _crear_partida(client)["id"]
    _turno(client, p, a, [])
    t2 = _turno(client, p, b, []).json()
    _turno(client, p, a, [1])
    _turno(client, p, a, [2])

    def bolas():
        return {s["id"]: s["bolas_metidas"] for s in client.get("/api/jugadores/stats").json()}

    def anulados():
        return [t["numero"] for t in client.get(f"/api/partidas/{p}/turnos").json() if t["anulado"]]

    assert bolas()[a] == 2
    editar(client, p, t2["id"], bolas_metidas=[8], falta_ids=[])      # Bob pierde en el 2
    assert anulados() == [3, 4] and bolas()[a] == 0
    assert client.get(f"/api/partidas/{p}/estado").json()["bolas_metidas"] == [8]
    editar(client, p, t2["id"], bolas_metidas=[], falta_ids=[])       # era un error: todo vuelve
    assert anulados() == [] and bolas()[a] == 2
    assert client.get(f"/api/partidas/{p}").json()["estado"] == "en_curso"


def test_al_corregir_no_cuentan_las_bolas_que_entraron_despues(client):
    """La 8 metida con bolas en la mesa pierde, aunque esas bolas entren en turnos posteriores."""
    a, b = _ids_jugadores(client)
    p = _crear_partida(client)["id"]
    _turno(client, p, a, [9])
    _turno(client, p, a, [1])                       # lisas
    t = _turno(client, p, a, [2]).json()
    _turno(client, p, a, [3, 4, 5, 6, 7])
    r = editar(client, p, t["id"], bolas_metidas=[8], falta_ids=[])
    assert r["partida_finalizada"] and r["ganador_equipo"] == 2


@pytest.mark.parametrize("modalidad, bola", [("bola8", 8), ("bola9", 9)])
def test_logro_golden_break_en_las_dos_modalidades(client, modalidad, bola):
    a, _ = _ids_jugadores(client)
    r = _turno(client, _crear_partida(client, modalidad)["id"], a, [bola]).json()
    assert "golden_break" in [l["logro_id"] for l in r["logros_nuevos"]]


def test_filtrar_por_fecha_con_zona_horaria(client):
    _crear_partida(client)
    for ruta in ("jugadores/stats", "jugadores/juego", "jugadores/aura", "faltas"):
        assert client.get(f"/api/{ruta}", params={"desde": "2026-01-01T00:00:00Z"}).status_code == 200, ruta
