"""Wrapped: el año de cada jugador y del grupo."""
from datetime import datetime, timedelta

from sqlmodel import Session

from app import logic_wrapped as lw
from app.database import get_session
from app.logic_fin import MotivoFin
from app.main import app
from app.models import Partida
from tests.test_api import _crear_partida, _ids_jugadores, _turno, client_fixture  # noqa: F401  (fixture `client`)
from tests.test_juego import _partida

T0 = datetime(2026, 5, 6, 18)
FALTAS = {1: lw.BLANCA, 2: "Doble golpe", 3: "Tres faltas consecutivas"}


def _jugada(*turnos, pid, cuando=None, equipos=None, minutos=10, **kw):
    pj = _partida(*turnos, pid=pid, **kw)
    pj.partida.fecha = cuando or T0 + timedelta(minutes=20 * pid)
    pj.partida.fecha_fin = pj.partida.fecha + timedelta(minutes=minutos) if minutos else None
    pj.equipos = equipos or pj.equipos
    return pj


def _contar(*partidas, fin=None):
    return lw.contar(list(partidas), FALTAS, fin or {})


def test_racha_y_gente():
    c = _contar(*[_jugada((1, []), pid=i, ganador=g) for i, g in enumerate([1, 1, 1, 2, 1])])
    assert (c[1].partidas, c[1].victorias) == (5, 4)
    assert (c[1].racha.valor, c[1].racha.partida_id) == (3, 2)
    assert vars(lw.victima(c[1])) == {"jugador_id": 2, "ganadas": 4, "jugadas": 5}
    assert lw.bestia_negra(c[1]) is None
    assert lw.victima(c[2]) is None
    assert lw.bestia_negra(c[2]).jugador_id == 1


def test_con_pocos_cruces_no_hay_victima():
    c = _contar(_jugada((1, []), pid=1), _jugada((1, []), pid=2))
    assert lw.victima(c[1]) is None


def test_la_pareja_no_es_rival():
    equipos = {1: 1, 3: 1, 2: 2, 4: 2}
    c = _contar(_jugada((1, []), pid=1, equipos=equipos))
    assert vars(lw.mejor_pareja(c[1])) == {"jugador_id": 3, "ganadas": 1, "jugadas": 1}
    assert set(c[1].rivales) == {2, 4}
    assert lw.mejor_pareja(c[2]) is None      # han perdido juntos


def test_noches_y_partidas_sin_cerrar():
    c = _contar(_jugada((1, []), pid=1), _jugada((1, []), pid=2, minutos=None),
                _jugada((1, []), pid=3, cuando=T0 + timedelta(days=1), minutos=600))
    assert len(c[1].noches) == 2
    assert c[1].duracion == timedelta(minutes=10)


def test_faltas_y_perder_por_la_8():
    pj = _jugada((1, [], 1), (2, []), (1, [], 1), (2, []), (1, [8], 2), pid=1, ganador=2)
    c = _contar(pj, fin={1: (pj.turnos[-1], MotivoFin(texto="Bola 8 ilegal", por_falta=True))})
    assert c[1].con_falta == 3
    assert c[1].faltas.most_common(1) == [(lw.BLANCA, 2)]
    assert (c[1].perdidas_8, c[2].perdidas_8) == (1, 0)


def test_tres_faltas_no_es_la_falta_mas_repetida():
    c = _contar(*[_jugada((1, [], 3), pid=i, ganador=2) for i in range(3)])
    assert not c[1].faltas


def test_personajes_sin_repetir_y_con_pocas_partidas():
    partidas = [_jugada((2, []), (1, [1]), (1, []), (2, [], 1), pid=i) for i in range(5)]
    partidas.append(_jugada((3, []), pid=9, equipos={3: 1, 1: 2}))
    p = lw.personajes(_contar(*partidas))
    assert p[3] is lw.SIN_PERSONAJE
    assert p[1].titulo == "El Francotirador"
    assert p[2].titulo != p[1].titulo
    assert "50 %" in p[1].frase


def test_premio_empatado_es_de_los_dos():
    c = _contar(_jugada((1, []), pid=1))
    assert next(p for p in lw.premios(c) if p.emoji == "🔋").jugadores == [1, 2]


def _fechar(partida_id, fecha):
    with next(app.dependency_overrides[get_session]()) as s:
        s.get(Partida, partida_id).fecha = fecha
        s.commit()


def test_api_filtra_por_anio_y_cuadra_con_las_estadisticas(client):
    alice, bob = _ids_jugadores(client)
    ids = []
    for bolas in ([1, 8], [1, 2, 8], [8]):
        pid = _crear_partida(client)["id"]
        ids.append(pid)
        assert _turno(client, pid, alice, bolas).status_code == 201
    # En Madrid ya era 2026 / todavía 2026 / ya 2027
    for pid, fecha in zip(ids, (datetime(2025, 12, 31, 23, 30), datetime(2026, 12, 31, 22, 30),
                                datetime(2026, 12, 31, 23, 30))):
        _fechar(pid, fecha)

    r = client.get("/api/wrapped/2026").json()
    assert r["grupo"]["partidas"] == 2
    yo = next(j for j in r["jugadores"] if j["jugador_id"] == alice)
    assert (yo["partidas"], yo["victorias"], yo["racha"]["valor"], yo["tiro"]) == (2, 2, 2, None)
    assert client.get("/api/wrapped/2027").json()["grupo"]["partidas"] == 1

    # Con todas en el mismo año, las mismas cifras que la página de estadísticas
    for pid in ids:
        _fechar(pid, datetime(2026, 5, 1, pid))
    yo = next(j for j in client.get("/api/wrapped/2026").json()["jugadores"] if j["jugador_id"] == alice)
    stats = client.get(f"/api/jugadores/{alice}/stats").json()
    assert (yo["partidas"], yo["victorias"], yo["bolas"], yo["racha"]["valor"], yo["visita"]["valor"]) == (
        stats["partidas_jugadas"], stats["partidas_ganadas"], stats["bolas_metidas"],
        stats["racha_mejor"], stats["max_bolas_seguidas"])


def test_api_anio_sin_partidas(client):
    assert client.get("/api/wrapped/2020").json() == {"anio": 2020, "fuera": [], "jugadores": [], "grupo": None}


def test_quien_no_sale_se_lleva_sus_partidas(client):
    alice, bob = _ids_jugadores(client)
    eva = client.post("/api/jugadores", json={"nombre": "Eva"}).json()["id"]
    for rival in (bob, eva):
        pid = client.post("/api/partidas", json={"equipo1": {"jugador_ids": [alice]},
                                                 "equipo2": {"jugador_ids": [rival]}}).json()["id"]
        assert _turno(client, pid, alice, [8]).status_code == 201
        _fechar(pid, datetime(2026, 5, 1, pid))

    def ver():
        r = client.get("/api/wrapped/2026").json()
        return {j["nombre"]: j["partidas"] for j in r["jugadores"]}, [f["nombre"] for f in r["fuera"]], r["grupo"]

    assert ver()[:2] == ({"Alice": 2, "Bob": 1, "Eva": 1}, [])
    client.patch(f"/api/jugadores/{eva}/wrapped", json={"en_wrapped": False})
    quienes, fuera, grupo = ver()
    assert (quienes, fuera, grupo["partidas"]) == ({"Alice": 1, "Bob": 1}, ["Eva"], 1)
    client.patch(f"/api/jugadores/{alice}/wrapped", json={"en_wrapped": False})
    assert ver() == ({}, ["Alice", "Eva"], None)
    client.patch(f"/api/jugadores/{alice}/wrapped", json={"en_wrapped": True})
    client.patch(f"/api/jugadores/{eva}/wrapped", json={"en_wrapped": True})
    assert ver()[0] == {"Alice": 2, "Bob": 1, "Eva": 1}
