"""Tiros de la cámara: emparejado con los turnos, vídeo y limpieza al borrar."""
from datetime import datetime, timedelta

import pytest
from sqlmodel import Session, select

from app.logic_tiros import emparejar
from app.models import Tiro, Turno
from app.routers import tiros as rutas
from tests.test_api import client_fixture  # noqa: F401  (fixture `client`)

T0 = datetime(2026, 12, 27, 10, 50)
MP4 = b"\x00\x00\x00\x18ftypisom" + bytes(range(256)) * 8
FALTAS = {2: "No toca objetivo legal", 6: "Tocar bolas con cuerpo/taco"}


def _tiros(*metidas, enlaces=None):
    res = []
    for i, m in enumerate(metidas):
        t = Tiro(id=100 + i, partida_id=1, inicio=T0 + timedelta(seconds=20 * i), duracion=8,
                 turno_id=(enlaces or {}).get(i))
        t.metidas_json = str(list(m))
        res.append(t)
    return res


def _turnos(*filas):
    res = []
    for i, (bolas, *faltas) in enumerate(filas):
        t = Turno(id=i + 1, partida_id=1, jugador_id=1, numero=i + 1)
        t.bolas_metidas, t.faltas_ids = bolas, faltas
        res.append(t)
    return res


def test_emparejar_en_orden():
    assert emparejar(_tiros([], [3], []), _turnos(([],), ([3],), ([],)), FALTAS) == {100: 1, 101: 2, 102: 3}


def test_turno_por_apuntar_no_descoloca_los_demas():
    assert emparejar(_tiros([], []), _turnos(([],)), FALTAS) == {100: 1}


def test_falta_sin_tiro_se_queda_sin_video():
    # Partida 106: turno 28 = tocar bolas con el cuerpo, sin tiro que grabar
    turnos = _turnos(([4], 2), ([], 6), ([0, 8],))
    assert emparejar(_tiros([4], [0, 8]), turnos, FALTAS) == {100: 1, 101: 3}


def test_tiro_con_bolas_distintas_sigue_en_su_turno():
    # Es el caso que interesa ver en vídeo: la cámara y el turno no coinciden
    assert emparejar(_tiros([], [9], [5]), _turnos(([],), ([1],), ([5],)), FALTAS) == {100: 1, 101: 2, 102: 3}


def test_la_9_que_vuelve_a_la_mesa_tambien_cayo():
    turnos = _turnos(([0],), ([3],))
    turnos[0].es_respot = True      # la cámara vio entrar la 0 y la 9; el turno solo guarda la 0
    tiros = _tiros([0, 9], [3])
    assert emparejar(tiros, turnos, FALTAS) == {100: 1, 101: 2}
    assert turnos[0].bolas_caidas == [0, 9]


def test_el_enlace_de_la_camara_manda():
    tiros = _tiros([], [], enlaces={0: 2})
    assert emparejar(tiros, _turnos(([],), ([],)), FALTAS) == {100: 2}


@pytest.fixture
def partida(client, tmp_path, monkeypatch):
    monkeypatch.setattr(rutas, "CLIPS_DIR", tmp_path)
    j = [x["id"] for x in client.get("/api/jugadores").json()]
    return client.post("/api/partidas", json={
        "equipo1": {"jugador_ids": [j[0]]}, "equipo2": {"jugador_ids": [j[1]]}}).json()


def _turno(client, p, bolas=()):
    actual = client.get(f"/api/partidas/{p['id']}").json()
    return client.post(f"/api/partidas/{p['id']}/turnos", json={
        "jugador_id": actual["siguiente_jugador_id"], "bolas_metidas": list(bolas)}).json()


def _tiro(client, p, s=0, **extra):
    r = client.post(f"/api/partidas/{p['id']}/tiros", json={
        "inicio": (T0 + timedelta(seconds=s)).isoformat(), "duracion": 8, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_guardar_y_ver_un_clip(client, partida):
    turno = _turno(client, partida, [3])
    t = _tiro(client, partida, turno_id=turno["id"], metidas=[3], toca=3, toca_segura=True,
              antes={"3": [0.5, 0.25]}, despues={})
    assert t["clip"] is None and client.get(f"/api/tiros/{t['id']}/clip").status_code == 404
    assert client.put(f"/api/tiros/{t['id']}/clip", content=MP4).status_code == 204
    visto = client.get(f"/api/partidas/{partida['id']}/tiros").json()[0]
    assert visto["turno_id"] == turno["id"] and visto["metidas"] == [3]
    assert client.get(visto["clip"]).content == MP4
    r = client.get(visto["clip"], headers={"Range": "bytes=10-19"})
    assert r.status_code == 206 and r.content == MP4[10:20]


def test_solo_acepta_mp4_de_tamano_normal(client, partida, monkeypatch):
    t = _tiro(client, partida)
    assert client.put(f"/api/tiros/{t['id']}/clip", content=b"<html>no soy un video").status_code == 400
    monkeypatch.setattr(rutas, "CLIP_MAX", 100)
    assert client.put(f"/api/tiros/{t['id']}/clip", content=MP4).status_code == 413
    assert client.get(f"/api/partidas/{partida['id']}/tiros").json()[0]["clip"] is None


def test_reenviar_un_tiro_no_lo_duplica(client, partida):
    a, b = _tiro(client, partida, 0), _tiro(client, partida, 0.3, metidas=[5])
    assert a["id"] == b["id"]
    assert [t["metidas"] for t in client.get(f"/api/partidas/{partida['id']}/tiros").json()] == [[5]]


def test_no_enlaza_turnos_de_otra_partida(client, partida):
    r = client.post(f"/api/partidas/{partida['id']}/tiros",
                    json={"inicio": T0.isoformat(), "duracion": 8, "turno_id": 999})
    assert r.status_code == 404


def test_deshacer_no_deja_el_tiro_en_el_turno_siguiente(client, partida):
    """SQLite reutiliza el id del último turno borrado."""
    _turno(client, partida)
    turno = _turno(client, partida, [3])
    _tiro(client, partida, 0)
    t = _tiro(client, partida, 20, turno_id=turno["id"], metidas=[3])
    client.delete(f"/api/partidas/{partida['id']}/turnos/ultimo")
    tiros = {x["id"]: x["turno_id"] for x in client.get(f"/api/partidas/{partida['id']}/tiros").json()}
    assert tiros[t["id"]] is None


def test_eliminar_la_partida_borra_sus_clips(client, partida, tmp_path):
    t = _tiro(client, partida)
    client.put(f"/api/tiros/{t['id']}/clip", content=MP4)
    assert (tmp_path / str(partida["id"])).exists()
    client.delete(f"/api/partidas/{partida['id']}")
    assert not (tmp_path / str(partida["id"])).exists()
    assert client.get(f"/api/tiros/{t['id']}/clip").status_code == 404


def test_apuntar_los_rebotes_de_un_tiro_ya_guardado(client):
    from tests.test_api import _crear_partida
    p = _crear_partida(client)["id"]
    t = client.post(f"/api/partidas/{p}/tiros", json={"inicio": T0.isoformat(), "duracion": 8}).json()["id"]
    assert client.put(f"/api/tiros/{t}/rebotes", json={"bandas_blanca": 1, "entradas": {"3": [1, 5]}}).status_code == 204
    assert client.put("/api/tiros/999/rebotes", json={}).status_code == 404
