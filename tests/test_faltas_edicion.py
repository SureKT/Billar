"""Faltas múltiples al editar/insertar turnos, y faltas deducidas tras corregir uno anterior."""
import pytest

from tests.test_api import client_fixture  # noqa: F401  (fixture `client`)


@pytest.fixture
def partida(client):
    a, b = (client.post("/api/jugadores", json={"nombre": n}).json()["id"] for n in ("Ana", "Bea"))
    p = client.post("/api/partidas", json={
        "modalidad": "bola8", "equipo1": {"jugador_ids": [a]}, "equipo2": {"jugador_ids": [b]},
        "primer_jugador_id": a,
    }).json()
    return p["id"], a, b


@pytest.fixture
def falta(client):
    return {f["nombre"]: f["id"] for f in client.get("/api/faltas").json()}


def turno(client, pid, jugador, bolas=(), faltas=()):
    r = client.post(f"/api/partidas/{pid}/turnos", json={
        "jugador_id": jugador, "bolas_metidas": list(bolas), "falta_ids": list(faltas),
        "falta_id": faltas[0] if faltas else None})
    assert r.status_code == 201, r.text
    return r.json()


def editar(client, pid, tid, **datos):
    r = client.post(f"/api/partidas/{pid}/turnos/{tid}/editar", json=datos)
    assert r.status_code == 200, r.text
    return r.json()


def test_editar_conserva_todas_las_faltas(client, partida, falta):
    pid, a, _ = partida
    dos = [falta["Falta de banda"], falta["Pie en el suelo"]]
    t = turno(client, pid, a, faltas=dos)
    editar(client, pid, t["id"], bolas_metidas=[3], falta_ids=dos)
    [t] = client.get(f"/api/partidas/{pid}/turnos").json()
    assert t["faltas_ids"] == dos and t["falta_id"] == dos[0] and t["bolas_metidas"] == [3]


def test_cuenta_la_falta_mas_grave(client, partida, falta):
    pid, a, _ = partida
    t = turno(client, pid, a)
    r = editar(client, pid, t["id"], bolas_metidas=[0],
               falta_ids=[falta["Pie en el suelo"], falta["Tronera incorrecta"]])
    assert r["falta_id"] == falta["Tronera incorrecta"] and r["ganador_equipo"] == 2
    assert set(r["faltas_ids"]) == {falta["Blanca dentro (Scratch)"], falta["Pie en el suelo"], falta["Tronera incorrecta"]}


def test_quitar_la_blanca_quita_su_falta(client, partida, falta):
    pid, a, _ = partida
    t = turno(client, pid, a, bolas=[0], faltas=[falta["Blanca dentro (Scratch)"], falta["Pie en el suelo"]])
    r = editar(client, pid, t["id"], bolas_metidas=[], falta_ids=[falta["Pie en el suelo"]])
    assert r["faltas_ids"] == [falta["Pie en el suelo"]]
    assert editar(client, pid, t["id"], bolas_metidas=[], falta_ids=[])["falta_id"] is None


def test_insertar_con_varias_faltas(client, partida, falta):
    pid, a, b = partida
    turno(client, pid, a)
    dos = [falta["Falta de banda"], falta["Doble golpe"]]
    r = client.post(f"/api/partidas/{pid}/turnos/insertar", json={
        "despues_de_numero": 1, "jugador_id": b, "bolas_metidas": [], "falta_ids": dos})
    assert r.json()["turnos"][1]["faltas_ids"] == dos


def test_corregir_una_de_las_tres_faltas_reabre_la_partida(client, partida, falta):
    """Las tres faltas las deduce la app: si una no lo era, la partida sigue."""
    pid, a, b = partida
    f = falta["No toca objetivo legal"]
    primero = turno(client, pid, a, faltas=[f])
    turno(client, pid, b)
    turno(client, pid, a, faltas=[f])
    turno(client, pid, b)
    ultimo = turno(client, pid, a, faltas=[f])
    assert ultimo["partida_finalizada"] and ultimo["falta_id"] == falta["Tres faltas consecutivas"]
    r = editar(client, pid, primero["id"], bolas_metidas=[], falta_ids=[])
    assert not r["partida_finalizada"]
    assert client.get(f"/api/partidas/{pid}/turnos").json()[-1]["falta_id"] == f


def test_apuntar_la_bola_que_faltaba_hace_legal_la_8(client, partida, falta):
    pid, a, b = partida
    turno(client, pid, a)
    turno(client, pid, b, bolas=[9])
    turno(client, pid, b)
    casi = turno(client, pid, a, bolas=[1, 2, 3, 4, 5, 6])      # la 7 no se vio
    fin = turno(client, pid, a, bolas=[8])
    assert fin["ganador_equipo"] == 2 and fin["falta_id"] == falta["Bola 8 ilegal"]
    r = editar(client, pid, casi["id"], bolas_metidas=[1, 2, 3, 4, 5, 6, 7], falta_ids=[])
    assert r["ganador_equipo"] == 1
    assert client.get(f"/api/partidas/{pid}/turnos").json()[-1]["falta_id"] is None


def test_poner_y_quitar_la_falta_al_meter_la_9(client, falta):
    """Con falta la 9 vuelve a la mesa y se sigue jugando; sin ella, gana."""
    a, b = (client.post("/api/jugadores", json={"nombre": n}).json()["id"] for n in ("Eva", "Leo"))
    pid = client.post("/api/partidas", json={
        "modalidad": "bola9", "equipo1": {"jugador_ids": [a]}, "equipo2": {"jugador_ids": [b]},
        "primer_jugador_id": a}).json()["id"]
    t = turno(client, pid, a, bolas=[3, 9])
    assert t["ganador_equipo"] == 1
    r = editar(client, pid, t["id"], bolas_metidas=[3, 9], falta_ids=[falta["Doble golpe"]])
    assert r["es_respot"] and r["bolas_metidas"] == [3] and not r["partida_finalizada"]
    r = editar(client, pid, t["id"], bolas_metidas=[3, 9], falta_ids=[])
    assert not r["es_respot"] and r["bolas_metidas"] == [3, 9] and r["ganador_equipo"] == 1
