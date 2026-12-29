"""Interruptor del modo automático y latido del servicio de la cámara."""
import pytest

from app.routers import camara
from tests.test_api import client_fixture  # noqa: F401  (fixture `client`)


@pytest.fixture(autouse=True)
def sin_latidos(monkeypatch):
    monkeypatch.setattr(camara, "_latido", camara._Latido())


def crear(client, modalidad="bola8", turnos=0):
    ids = [client.post("/api/jugadores", json={"nombre": f"{n}{modalidad}{turnos}"}).json()["id"] for n in "AB"]
    p = client.post("/api/partidas", json={
        "modalidad": modalidad, "equipo1": {"jugador_ids": ids[:1]}, "equipo2": {"jugador_ids": ids[1:]},
        "primer_jugador_id": ids[0]}).json()
    for i in range(turnos):
        client.post(f"/api/partidas/{p['id']}/turnos", json={"jugador_id": ids[i % 2]})
    return p["id"]


def latido(client, emitiendo=True, partida_id=None):
    return client.post("/api/camara/latido", json={"emitiendo": emitiendo, "partida_id": partida_id}).json()


def poner(client, activo, partida_id=None):
    return client.put("/api/camara/automatico", json={"activo": activo, "partida_id": partida_id}).json()


def test_de_serie_automatico_y_sin_camara(client):
    assert client.get("/api/camara").json() == {"emitiendo": False, "automatico": True, "partida_id": None}


def test_emite_mientras_haya_latidos(client, monkeypatch):
    latido(client, partida_id=5)
    assert client.get("/api/camara").json() == {"emitiendo": True, "automatico": True, "partida_id": 5}
    monkeypatch.setattr(camara, "CADUCA_S", 0.0)      # el servicio se cae
    assert client.get("/api/camara").json()["emitiendo"] is False


def test_sin_senal_no_emite_aunque_el_servicio_funcione(client):
    latido(client, emitiendo=False)
    assert client.get("/api/camara").json()["emitiendo"] is False


def test_el_servicio_recibe_el_cambio_y_desde_cuando(client):
    assert latido(client) == {"automatico": True, "desde": None, "seguir": None}
    poner(client, False)
    assert latido(client)["automatico"] is False
    poner(client, True)
    r = latido(client)
    assert r["automatico"] is True and r["desde"]
    poner(client, True)                               # ya lo estaba: no mueve la hora
    assert latido(client)["desde"] == r["desde"]


def test_seguir_una_partida_ya_empezada(client):
    pid = crear(client, turnos=2)
    latido(client)
    assert poner(client, True, pid)["partida_id"] == pid
    assert latido(client)["seguir"] == pid
    assert latido(client, partida_id=pid)["seguir"] is None   # enganchada: no se repite
    assert client.get("/api/camara").json()["partida_id"] == pid


@pytest.mark.parametrize("modalidad, turnos, seguir", [("bola8", 0, False), ("bola9", 0, False), ("bola9", 2, True)])
def test_se_engancha_solo_con_la_partida_empezada(client, modalidad, turnos, seguir):
    pid = crear(client, modalidad, turnos)
    poner(client, True, pid)
    assert latido(client)["seguir"] == (pid if seguir else None)


def test_apagarlo_cancela_el_enganche(client):
    pid = crear(client, turnos=1)
    poner(client, True, pid)
    poner(client, False)
    assert latido(client)["seguir"] is None
