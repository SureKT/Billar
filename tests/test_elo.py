"""Elo de los jugadores y ventaja sugerida."""
from datetime import datetime, timedelta

import pytest

from app.logic_elo import INICIAL, K, MAX_COMODINES, MIN_PARTIDAS, Resultado, calcular_elo, sugerir_ventaja
from app.servicios.elo import ranking_elo
from tests.conftest import crear_partida
from tests.test_api import _ids_jugadores, client_fixture  # noqa: F401  (fixture `client`)


def _gana(a, b, veces=1, **kw):
    a, b = ([x] if isinstance(x, int) else x for x in (a, b))
    return [Resultado(i, a, b, 1, **kw) for i in range(veces)]


def _puntos(resultados):
    return {j: n.puntos for j, n in calcular_elo(resultados).items()}


def test_entre_iguales_se_mueve_media_k_y_no_se_crean_puntos():
    assert _puntos(_gana(1, 2)) == {1: INICIAL + K / 2, 2: INICIAL - K / 2}


def test_ganar_a_alguien_mejor_vale_mas():
    previas = _gana(1, 2, 10)
    def cambio(r):
        return calcular_elo(previas + r)[r[0].equipo1[0]].historial[-1].cambio
    assert cambio(_gana(2, 1)) > K / 2 > cambio(_gana(1, 2)) > 0


def test_por_parejas_los_dos_se_mueven_igual():
    niveles = calcular_elo(_gana(1, 3, 5) + _gana([1, 2], [3, 4]))
    cambios = [niveles[j].historial[-1].cambio for j in (1, 2, 3, 4)]
    assert cambios[0] == cambios[1] == -cambios[2] == -cambios[3] > 0


def test_ganar_con_comodines_vale_menos():
    con = _puntos(_gana(1, 2, ventaja_equipo=1, ventaja_comodines=3))[1]
    contra = _puntos(_gana(1, 2, ventaja_equipo=2, ventaja_comodines=3))[1]
    assert con < INICIAL + K / 2 < contra


def test_quien_no_se_ha_cruzado_va_en_otro_grupo():
    # 5 llega a 1 a través de 2; 7 y 8 solo han jugado entre ellos
    niveles = calcular_elo(_gana(7, 8, 5) + _gana(1, 2, 5) + _gana(5, 2, 5))
    assert {j: n.grupo for j, n in niveles.items()} == {1: 0, 2: 0, 5: 0, 7: 1, 8: 1}
    v = sugerir_ventaja(niveles, [1], [7])
    assert v.prob_equipo1 is None and v.comodines == 0 and v.faltan == []


def test_ventaja_para_el_flojo_y_deja_la_partida_cerca_del_50():
    niveles = calcular_elo(_gana(1, 2, 6))
    v = sugerir_ventaja(niveles, [1], [2])
    assert v.equipo == 2 and 0 < v.comodines < MAX_COMODINES
    assert v.probs[0] == v.prob_equipo1 > 0.6
    assert min(v.probs, key=lambda p: abs(p - .5)) == v.probs[v.comodines]
    assert sugerir_ventaja(niveles, [2], [1]).equipo == 1


def test_sin_partidas_suficientes_no_se_sugiere():
    niveles = calcular_elo(_gana(1, 2, MIN_PARTIDAS) + _gana(1, 3))
    assert sugerir_ventaja(niveles, [1], [3]).faltan == [3]
    assert sugerir_ventaja(niveles, [1], [99]).faltan == [99]


def test_el_ranking_va_por_fecha_y_salta_las_que_no_terminaron(session):
    ahora = datetime(2026, 1, 1)
    for dias, ganador in ((2, 2), (1, 1), (3, None)):      # guardadas en desorden
        p, j1, j2 = crear_partida(session)
        p.fecha = ahora + timedelta(days=dias)
        if ganador:
            p.estado, p.ganador_equipo = "finalizada", ganador
        session.add(p)
    session.commit()
    filas = {f.jugador_id: f for f in ranking_elo(session)}
    assert [c.cambio > 0 for c in filas[j1.id].historial] == [True, False]
    for f in filas.values():
        previo = INICIAL
        for c in f.historial:
            assert previo + c.cambio == c.puntos      # lo que se ve en pantalla cuadra
            previo = c.puntos


def test_api_crear_con_ventaja(client):
    a, b = _ids_jugadores(client)
    base = {"modalidad": "bola8", "equipo1": {"jugador_ids": [a]}, "equipo2": {"jugador_ids": [b]}}
    p = client.post("/api/partidas", json=base | {"ventaja_equipo": 2, "ventaja_comodines": 2}).json()
    leida = client.get(f"/api/partidas/{p['id']}").json()
    assert (leida["ventaja_equipo"], leida["ventaja_comodines"]) == (2, 2)
    p = client.post("/api/partidas", json=base | {"ventaja_equipo": 2}).json()
    assert (p["ventaja_equipo"], p["ventaja_comodines"]) == (None, 0)


@pytest.mark.parametrize("ventaja", [{"ventaja_comodines": 2}, {"ventaja_equipo": 1, "ventaja_comodines": MAX_COMODINES + 1},
                                     {"ventaja_equipo": 3, "ventaja_comodines": 1}, {"ventaja_equipo": 1, "ventaja_comodines": -1}])
def test_api_ventaja_invalida(client, ventaja):
    a, b = _ids_jugadores(client)
    r = client.post("/api/partidas", json={"equipo1": {"jugador_ids": [a]}, "equipo2": {"jugador_ids": [b]}} | ventaja)
    assert r.status_code == 400


def test_api_elo_y_ventaja(client):
    a, b = _ids_jugadores(client)
    assert client.get("/api/elo").json() == []
    v = client.get(f"/api/elo/ventaja?equipo1={a}&equipo2={b}").json()
    assert v["faltan"] == [a, b] and v["prob_equipo1"] is None
    for mal in (f"equipo1={a}&equipo2={a}", f"equipo1=&equipo2={b}", f"equipo1=x&equipo2={b}"):
        assert client.get(f"/api/elo/ventaja?{mal}").status_code == 400
