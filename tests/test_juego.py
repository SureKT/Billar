"""Ataque, defensa y dificultad de los tiros."""
import json
from datetime import datetime, timedelta

import pytest

from app.logic_juego import PartidaJugada, calcular
from app.logic_punteria import CURVA, ajustar, facilidad, probabilidad
from app.models import Partida, Tiro, Turno
from tests.test_api import _crear_partida, _ids_jugadores, _turno, client_fixture  # noqa: F401  (fixture `client`)

T0 = datetime(2026, 12, 27, 10, 50)


def _partida(*turnos, ganador=1, modalidad="bola8", tiros=(), pid=1):
    """turnos: (jugador, bolas) o (jugador, bolas, falta_id). El jugador 1 va con lisas."""
    p = Partida(id=pid, modalidad=modalidad, estado="finalizada", ganador_equipo=ganador,
                equipo1_grupo="lisas", equipo2_grupo="rayadas")
    filas = []
    for i, (jugador, bolas, *falta) in enumerate(turnos):
        t = Turno(id=pid * 100 + i, partida_id=pid, jugador_id=jugador, numero=i + 1,
                  falta_id=falta[0] if falta else None)
        t.bolas_metidas = bolas
        filas.append(t)
    vistos = []
    for i, antes in tiros:
        t = Tiro(id=pid * 1000 + i, partida_id=pid, turno_id=filas[i].id, duracion=8, clip=True,
                 inicio=T0 + timedelta(seconds=20 * i), antes_json=json.dumps(antes))
        t.metidas_json = json.dumps(filas[i].bolas_metidas)
        vistos.append(t)
    return PartidaJugada(p, {1: 1, 2: 2}, filas, vistos)


def _juego(*partidas, contar=None):
    r = calcular(list(partidas), contar or {p.partida.id for p in partidas}, {})
    return {j["jugador_id"]: j for j in r["jugadores"]}, r


def test_la_defensa_se_mide_por_lo_que_saca_el_rival():
    # 1 mete 3 en dos visitas y el rival saca 1 en la única que le sigue
    j, _ = _juego(_partida((1, []), (2, []), (1, [1]), (1, [2]), (1, []), (2, [9]), (2, []), (1, [3])))
    assert (j[1]["visitas"], j[1]["ataque"], j[1]["encaja"], j[1]["balance"]) == (2, 1.5, 1.0, 0.5)


def test_el_saque_no_cuenta_ni_como_ataque_ni_como_defensa():
    j, _ = _juego(_partida((1, [1, 2]), (1, [3]), (1, []), (2, [9]), (2, [])))
    assert 1 not in j
    assert (j[2]["ataque"], j[2]["encaja"], j[2]["balance"]) == (1.0, None, None)


def test_quien_defiende_puede_tener_mejor_balance_que_quien_mete_mas():
    atacante = _partida((2, []), (1, [1]), (1, []), (2, [9]), (2, [10]), (2, []), pid=1)
    defensor = _partida((2, []), (1, []), (2, []), (1, []), (2, []), pid=2)
    a, _ = _juego(atacante)
    d, _ = _juego(defensor)
    assert a[1]["ataque"] > d[1]["ataque"] and d[1]["balance"] > a[1]["balance"]


def test_bolas_del_rival_no_suman_y_la_8_solo_si_gana():
    j, _ = _juego(_partida((2, []), (1, [9]), (2, []), (1, [8]), ganador=1))
    assert j[1]["ataque"] == 0.5
    j, _ = _juego(_partida((2, []), (1, [9]), (2, []), (1, [8]), ganador=2))
    assert j[1]["ataque"] == 0


def test_el_margen_baja_con_mas_partidas():
    una = [(2, []), (1, [1]), (2, [9]), (1, []), (2, [])]
    pocas, _ = _juego(_partida(*una))
    muchas, _ = _juego(*[_partida(*una, pid=i) for i in range(1, 21)])
    assert muchas[1]["balance"] == pocas[1]["balance"]
    assert muchas[1]["margen"] < pocas[1]["margen"]


def test_contar_filtra_partidas():
    j, _ = _juego(_partida((2, []), (1, [1]), pid=1), _partida((2, []), (1, []), pid=2), contar={2})
    assert j[1]["ataque"] == 0


# ── Dificultad ────────────────────────────────────────────────────────────────

def _f(legales=(1,), **bolas):
    return facilidad(json.dumps({k[1:]: v for k, v in bolas.items()}), tuple(legales))


def test_mas_cerca_y_mas_recto_es_mas_facil():
    facil = _f(b0=[0.25, 0.15], b1=[0.15, 0.09])
    lejos = _f(b0=[0.7, 0.8], b1=[0.4, 0.4])
    assert facil > lejos > 0


def test_una_bola_en_medio_quita_el_tiro():
    libre = _f(b0=[0.3, 0.17], b1=[0.15, 0.09])
    tapado = _f(b0=[0.3, 0.17], b1=[0.15, 0.09], b9=[0.22, 0.128])
    assert tapado < libre


def test_solo_cuentan_las_bolas_legales():
    pos = dict(b0=[0.25, 0.15], b9=[0.15, 0.09], b1=[0.5, 0.95])
    assert _f((9,), **pos) > _f((1,), **pos)


def test_sin_blanca_no_se_mide():
    assert _f(b1=[0.5, 0.5]) is None


def test_la_curva_se_acerca_a_los_datos_poco_a_poco():
    assert ajustar([]) == CURVA
    pocos = probabilidad(2.5, ajustar([(2.5, False)] * 3))
    muchos = probabilidad(2.5, ajustar([(2.5, False)] * 300))
    assert muchos < pocos < probabilidad(2.5)


# ── Con cámara ────────────────────────────────────────────────────────────────

FACIL = {"0": [0.25, 0.15], "1": [0.15, 0.09], "9": [0.15, 0.09]}
DIFICIL = {"0": [0.9, 0.95], "1": [0.5, 0.06], "9": [0.5, 0.06], "3": [0.52, 0.12], "11": [0.45, 0.12]}


def _con_camara(falta=None):
    # Turno 2: 1 mete la 1 (asigna grupos). 3: falla y deja un tiro difícil. 4: 2 no mete.
    fallo = (1, [], falta) if falta else (1, [])
    return _partida((2, []), (1, [1]), fallo, (2, []), (1, [8]),
                    tiros=[(1, {**FACIL, "9": [0.8, 0.8]}), (2, {**FACIL, "1": [0.9, 0.5]}), (3, DIFICIL)])


def test_punteria_y_mejor_defensa():
    j, r = _juego(_con_camara())
    c = j[1]["camara"]
    assert (c["tiros"], c["mete"], c["dejados"]) == (2, 0.5, 1)
    assert sum(n for _, n in c["tramos"]) == 2
    assert c["deja"] < 0.45
    assert (r["mejor_defensa"]["jugador_id"], r["mejor_defensa"]["turno"]) == (1, 3)
    assert r["tiro_dificil"]["turno"] == 2


def test_una_falta_no_es_buena_defensa():
    _, r = _juego(_con_camara(falta=2))
    assert r["mejor_defensa"] is None


def test_bola9_no_mide_dificultad():
    pj = _con_camara()
    pj.partida.modalidad = "bola9"
    j, r = _juego(pj)
    assert j[1]["camara"] is None and r["tiro_dificil"] is None


# ── API ───────────────────────────────────────────────────────────────────────

def test_endpoint(client):
    assert client.get("/api/jugadores/juego").json() == {"jugadores": [], "tiro_dificil": None, "mejor_defensa": None}
    a, b = _ids_jugadores(client)
    p = _crear_partida(client)
    for jugador, bolas in ((a, []), (b, [9]), (b, []), (a, [1]), (a, [])):
        assert _turno(client, p["id"], jugador, bolas).status_code == 201
    assert client.get("/api/jugadores/juego").json()["jugadores"] == []   # aún en curso
    _turno(client, p["id"], b, [8])                                       # antes de tiempo: pierde
    r = client.get("/api/jugadores/juego").json()
    j = {x["jugador_id"]: x for x in r["jugadores"]}
    assert (j[a]["ataque"], j[a]["encaja"], j[a]["balance"]) == (1.0, 0.0, 1.0)
    assert j[b]["ataque"] == 0.5
    assert client.get("/api/jugadores/juego?modalidad=bola9").json()["jugadores"] == []
    assert client.get("/api/jugadores/juego?desde=2100-01-01T00:00:00").json()["jugadores"] == []


@pytest.mark.parametrize("corte", [0.45, 0.7])
def test_los_tramos_estan_dentro_de_la_curva(corte):
    assert probabilidad(0) < corte < probabilidad(5)
