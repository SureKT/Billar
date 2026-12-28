"""Aviso a los móviles de cada turno que apunta la cámara, y último tiro para el modo TV."""
import json

import pytest

from app import events
from tests.test_api import client_fixture  # noqa: F401  (fixture `client`)
from tests.test_faltas_edicion import falta, partida  # noqa: F401  (fixtures)


@pytest.fixture
def mensajes(monkeypatch):
    enviados = []
    monkeypatch.setattr(events, "enviar", lambda pid, texto: enviados.append((pid, texto)))
    return enviados


def apuntar(client, pid, jugador, **datos):
    r = client.post(f"/api/partidas/{pid}/turnos", json={"jugador_id": jugador, **datos})
    assert r.status_code == 201, r.text
    return r.json()


def test_la_camara_avisa_con_el_turno_y_los_logros(client, partida, mensajes):
    pid, a, b = partida
    r = apuntar(client, pid, a, bolas_metidas=[8], camara=True)      # gana en el saque: hay logros
    assert mensajes[0] == (pid, "update")
    [aviso] = [json.loads(t) for _, t in mensajes[1:]]
    assert aviso["turno"] == r and r["logros_nuevos"]


def test_a_mano_no_avisa(client, partida, mensajes):
    pid, a, b = partida
    apuntar(client, pid, a, bolas_metidas=[1])
    assert mensajes == [(pid, "update")]


def test_ultimo_tiro_con_las_bolas_que_quedan(client, partida):
    pid, a, b = partida
    assert client.get(f"/api/partidas/{pid}/tiros/ultimo").json() is None
    t = apuntar(client, pid, a, bolas_metidas=[3])
    for i, (inicio, turno_id) in enumerate([("2026-12-28T10:00:00", t["id"]), ("2026-12-28T10:00:30", None)]):
        client.post(f"/api/partidas/{pid}/tiros", json={
            "inicio": inicio, "duracion": 6, "turno_id": turno_id, "metidas": [3] if turno_id else [],
            "despues": {"0": [0.5, 0.2 + i / 10], "8": [0.1, 0.9]}})
        r = client.get(f"/api/partidas/{pid}/tiros/ultimo").json()
        assert r["turno_id"] == turno_id and r["bolas"] == {"0": [0.5, 0.2 + i / 10], "8": [0.1, 0.9]}
    assert client.get("/api/partidas/999/tiros/ultimo").status_code == 404
