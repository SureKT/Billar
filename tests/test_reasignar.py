"""Al corregir un turno cambia a quién le tocaba después: la app propone reasignar los siguientes."""
import pytest

from tests.test_api import client_fixture  # noqa: F401  (fixture `client`)
from tests.test_faltas_edicion import editar, falta, partida, turno  # noqa: F401  (fixtures y ayudas)


def jugadores(client, pid):
    return [t["jugador_id"] for t in client.get(f"/api/partidas/{pid}/turnos").json()]


def auto(client, pid, bolas=(), faltas=()):
    """Turno como lo apunta la cámara: del jugador al que le toca."""
    return turno(client, pid, client.get(f"/api/partidas/{pid}").json()["siguiente_jugador_id"], bolas, faltas)


def reasignar(client, pid, propuesta):
    primero = propuesta["cambios"][0]
    r = client.post(f"/api/partidas/{pid}/turnos/reasignar",
                    json={"desde_turno_id": primero["turno_id"], "jugador_id": primero["jugador_id"]})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def bola_no_vista(client, partida):
    """Ana mete la 3 en el turno 2 de verdad, pero la cámara no la vio: desde ahí van cambiados."""
    pid, a, b = partida
    ts = [auto(client, pid, [1]), auto(client, pid), auto(client, pid, [9]), auto(client, pid), auto(client, pid)]
    assert jugadores(client, pid) == [a, a, b, b, a]
    return pid, a, b, ts


def test_propone_el_cambio_sin_aplicarlo(client, bola_no_vista):
    pid, a, b, ts = bola_no_vista
    r = editar(client, pid, ts[1]["id"], bolas_metidas=[3], falta_ids=[])
    # 3: Ana mete la 9 siendo lisas, no repite → 4: Bea → 5: Ana
    assert r["reasignar"]["cambios"] == [{"turno_id": ts[2]["id"], "numero": 3, "jugador_id": a}]
    assert jugadores(client, pid) == [a, a, b, b, a]


def test_reasignar_recalcula_desde_ahi(client, bola_no_vista):
    pid, a, b, ts = bola_no_vista
    r = editar(client, pid, ts[1]["id"], bolas_metidas=[3], falta_ids=[])
    assert [t["jugador_id"] for t in reasignar(client, pid, r["reasignar"])["turnos"]] == [a, a, a, b, a]
    p = client.get(f"/api/partidas/{pid}").json()
    assert p["equipo1_grupo"] == "lisas" and p["siguiente_jugador_id"] == b


def test_el_cambio_se_arrastra_en_cadena(client, partida):
    pid, a, b = partida
    ts = [auto(client, pid) for _ in range(5)]
    assert jugadores(client, pid) == [a, b, a, b, a]
    r = editar(client, pid, ts[1]["id"], bolas_metidas=[9], falta_ids=[])
    assert [(c["numero"], c["jugador_id"]) for c in r["reasignar"]["cambios"]] == [(3, b), (4, a), (5, b)]
    reasignar(client, pid, r["reasignar"])
    assert jugadores(client, pid) == [a, b, b, a, b]
    assert client.get(f"/api/partidas/{pid}").json()["siguiente_jugador_id"] == a


def test_no_propone_nada_si_no_cambia_a_quien_le_toca(client, partida, falta):
    pid, a, b = partida
    ts = [auto(client, pid) for _ in range(4)]
    assert editar(client, pid, ts[1]["id"], bolas_metidas=[], falta_ids=[falta["Falta de banda"]])["reasignar"] is None
    assert editar(client, pid, ts[3]["id"], bolas_metidas=[9], falta_ids=[])["reasignar"] is None   # es el último


def test_no_insiste_con_lo_que_se_dejo_como_estaba(client, partida):
    pid, a, b = partida
    ts = [auto(client, pid) for _ in range(6)]
    assert editar(client, pid, ts[1]["id"], bolas_metidas=[9], falta_ids=[])["reasignar"]
    assert editar(client, pid, ts[1]["id"], bolas_metidas=[9, 10], falta_ids=[])["reasignar"] is None


def test_cambiar_el_jugador_a_mano_no_se_discute(client, partida):
    pid, a, b = partida
    ts = [auto(client, pid) for _ in range(4)]
    r = editar(client, pid, ts[1]["id"], jugador_id=a, bolas_metidas=[], falta_ids=[])
    assert [(c["numero"], c["jugador_id"]) for c in r["reasignar"]["cambios"]] == [(3, b), (4, a)]


def test_insertar_y_eliminar_tambien_proponen(client, partida):
    pid, a, b = partida
    ts = [auto(client, pid) for _ in range(3)]
    r = client.post(f"/api/partidas/{pid}/turnos/insertar",
                    json={"despues_de_numero": 1, "jugador_id": b, "bolas_metidas": []}).json()
    assert [(c["numero"], c["jugador_id"]) for c in r["reasignar"]["cambios"]] == [(3, a), (4, b)]
    r = client.post(f"/api/partidas/{pid}/turnos/{r['turnos'][1]['id']}/eliminar")
    assert r.status_code == 200 and r.json()["reasignar"] is None     # vuelve a cuadrar
    r = client.post(f"/api/partidas/{pid}/turnos/{ts[1]['id']}/eliminar").json()
    assert [(c["numero"], c["jugador_id"]) for c in r["reasignar"]["cambios"]] == [(2, b)]


def test_insertar_y_eliminar_en_medio_renumeran(client, partida):
    pid, a, b = partida
    ids = [auto(client, pid)["id"] for _ in range(5)]
    r = client.post(f"/api/partidas/{pid}/turnos/insertar",
                    json={"despues_de_numero": 2, "jugador_id": a, "bolas_metidas": [5]}).json()["turnos"]
    nuevo = r[2]["id"]
    assert [(t["numero"], t["id"]) for t in r] == list(enumerate([*ids[:2], nuevo, *ids[2:]], 1))
    r = client.post(f"/api/partidas/{pid}/turnos/{ids[0]}/eliminar").json()["turnos"]
    assert [(t["numero"], t["id"]) for t in r] == list(enumerate([ids[1], nuevo, *ids[2:]], 1))


def test_eliminar_un_saque_que_no_era(client, partida):
    """La cámara tomó por saque un tiro de prueba: quien sacaba sigue siendo el mismo."""
    pid, a, b = partida
    ts = [auto(client, pid) for _ in range(3)]
    r = client.post(f"/api/partidas/{pid}/turnos/{ts[0]['id']}/eliminar").json()
    assert [(c["numero"], c["jugador_id"]) for c in r["reasignar"]["cambios"]] == [(1, a), (2, b)]
    reasignar(client, pid, r["reasignar"])
    assert jugadores(client, pid) == [a, b]


def test_avisa_si_cambia_el_ganador(client, partida):
    pid, a, b = partida
    auto(client, pid)
    auto(client, pid, [9])                                 # Bea, rayadas
    auto(client, pid)
    auto(client, pid)
    casi = auto(client, pid)                               # Bea metió la 10 y no se vio
    assert auto(client, pid, [8])["ganador_equipo"] == 2   # parece que Ana mete la 8 antes de tiempo
    r = editar(client, pid, casi["id"], bolas_metidas=[10], falta_ids=[])
    assert r["ganador_equipo"] == 2 and r["reasignar"]["ganador_equipo"] == 1
    reasignar(client, pid, r["reasignar"])
    assert client.get(f"/api/partidas/{pid}").json()["ganador_equipo"] == 1


def test_la_bola_en_mano_sigue_a_la_falta(client, partida, falta):
    pid, a, b = partida
    ts = [auto(client, pid) for _ in range(3)]
    editar(client, pid, ts[0]["id"], bolas_metidas=[], falta_ids=[falta["Doble golpe"]])
    assert [t["bola_en_mano"] for t in client.get(f"/api/partidas/{pid}/turnos").json()] == [False, True, False]


@pytest.mark.parametrize("borrar", ["deshacer", "eliminar"])
def test_quitar_el_saque_no_cambia_quien_saca(client, partida, borrar):
    pid, a, b = partida
    p = client.post("/api/partidas", json={
        "modalidad": "bola8", "equipo1": {"jugador_ids": [a]}, "equipo2": {"jugador_ids": [b]},
        "primer_jugador_id": b}).json()["id"]
    t = turno(client, p, b)
    if borrar == "deshacer":
        client.delete(f"/api/partidas/{p}/turnos/ultimo")
    else:
        client.post(f"/api/partidas/{p}/turnos/{t['id']}/eliminar")
    assert client.get(f"/api/partidas/{p}").json()["siguiente_jugador_id"] == b


def test_reasignar_un_turno_de_otra_partida(client, partida):
    pid, a, b = partida
    r = client.post(f"/api/partidas/{pid}/turnos/reasignar", json={"desde_turno_id": 999, "jugador_id": a})
    assert r.status_code == 404
