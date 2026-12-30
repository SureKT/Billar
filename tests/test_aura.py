"""Aura: puntos por tiros innecesariamente difíciles, extras y faltas."""
import json
from datetime import datetime

import pytest

from app import logic_aura as la
from app.logic_aura import calcular_aura, ranking, titulo
from app.logic_fin import MotivoFin
from tests.test_api import _crear_partida, _ids_jugadores, _turno, client_fixture  # noqa: F401  (fixture `client`)
from tests.test_juego import _bola9, _mesa, _partida

# La 1 está regalada; la 3, lejos y con mal ángulo; la 9 no molesta
MESA = {"0": [0.25, 0.15], "1": [0.15, 0.09], "3": [0.6, 0.75], "9": [0.9, 0.3]}
SOLO_3 = {k: v for k, v in MESA.items() if k != "1"}


def _aura(pj, cierre=None, toca=None):
    if toca is not None:
        pj.tiros[-1].toca, pj.tiros[-1].toca_segura = toca, True
    return [(a.motivo, a.jugador_id, a.puntos) for a in calcular_aura(pj, {}, cierre)]


def _tiro(bolas, mesa=MESA, falta=None, **kw):
    turno = (1, bolas, falta) if falta else (1, bolas)
    return _aura(_partida((2, []), turno, (2, []), tiros=[(1, mesa)]), **kw)


def test_meter_la_dificil_teniendo_una_facil_da_aura():
    [(motivo, jugador, puntos)] = _tiro([3])
    assert (motivo, jugador) == ("Tiro innecesario", 1)
    assert puntos >= la.TIRO * la.VENTAJA_MIN


def test_sin_alternativa_facil_no_es_innecesario():
    assert _tiro([3], mesa=SOLO_3) == []


@pytest.mark.parametrize("bolas, falta", [([1], None), ([], None), ([3], 2)])
def test_la_facil_el_fallo_y_la_falta_no_dan_aura_de_tiro(bolas, falta):
    assert "Tiro innecesario" not in [m for m, *_ in _tiro(bolas, falta=falta)]


def test_si_entran_dos_cuenta_a_la_que_tiraba():
    assert _tiro([1, 3]) == []                    # sin saber cuál, la fácil
    assert _tiro([1, 3], toca=3) == _tiro([3])


def test_una_combinacion_puntua_menos_porque_puede_ser_suerte():
    tapada = MESA | {"3": [0.98, 0.5], "2": [0.9, 0.5]}
    [(_, _, directa)] = _tiro([3], mesa=tapada, toca=3)
    [(_, _, combinada)] = _tiro([3], mesa=tapada, toca=2)
    assert 0 < combinada < directa


def test_bola9_solo_dan_aura_las_combinaciones():
    mesa = _mesa([0.25, 0.15], b1=[0.15, 0.09])
    def tiro(b):
        return _aura(_bola9((2, []), (1, [b]), (1, []), tiros=[(1, mesa)]))
    assert tiro(1) == []
    assert [m for m, *_ in tiro(9)] == ["Tiro innecesario"]


def test_sin_camara_no_hay_aura_ni_faltas():
    assert _aura(_partida((2, []), (1, [], 2))) == []


def test_racha_y_faltas():
    pj = _partida((2, []), (1, [1, 2]), (1, [3, 4]), (1, [5]), (1, []), (2, [], 2), tiros=[(4, SOLO_3)])
    assert _aura(pj) == [("Racha de 5", 1, la.RACHA + la.RACHA_EXTRA), ("Falta", 2, la.FALTA)]


def test_remontada_solo_si_gana_por_meritos():
    pj = _partida((2, [9, 10]), (2, [11, 12]), (2, []), (1, [1]), (1, [8]), tiros=[(2, SOLO_3)])
    cierre = pj.turnos[-1]
    assert ("Remontada", 1, la.REMONTADA) in _aura(pj, (cierre, MotivoFin(texto="Bola 8 válida", por_falta=False)))
    cierre.jugador_id = 2
    fin = _aura(pj, (cierre, MotivoFin(texto="Bola 8 ilegal", por_falta=True)))
    assert fin == [("Bola 8 ilegal", 2, la.PERDER_POR_FALTA)]


def test_ranking_suma_y_guarda_el_mejor_tiro():
    a = la.Aura(1, "Tiro innecesario", 300, 4, 40, 3)
    b = la.Aura(1, "Tiro innecesario", 600, 7, 70, 5)
    r = ranking([(1, [1, 2], [a, la.Aura(2, "Falta", -50, 2)]), (2, [1, 2], [b])])
    assert [(x["jugador_id"], x["puntos"], x["titulo"], x["partidas"]) for x in r] == [
        (1, 900, "Secundario", 2), (2, -50, "NPC", 2)]
    assert r[0]["mejor_tiro"]["tiro_id"] == 70 and r[1]["mejor_tiro"] is None


def test_titulos():
    assert [titulo(p) for p in (-1, 499, 500, 10_000)] == ["NPC", "NPC", "Secundario", "Aura infinita"]


def test_api(client):
    a, b = _ids_jugadores(client)
    p = _crear_partida(client)["id"]
    _turno(client, p, a, [])
    turno = _turno(client, p, b, [3]).json()["id"]
    client.post(f"/api/partidas/{p}/tiros", json={
        "inicio": datetime(2026, 12, 30).isoformat(), "duracion": 8, "turno_id": turno, "metidas": [3], "antes": MESA})
    assert client.get(f"/api/partidas/{p}/aura").json() is None      # en curso
    assert client.get("/api/jugadores/aura").json() == []
    _turno(client, p, b, [8])                                        # antes de tiempo: pierde
    detalle = client.get(f"/api/partidas/{p}/aura").json()
    assert {d["motivo"] for d in detalle} >= {"Tiro innecesario", "Bola 8 ilegal"}
    r = client.get("/api/jugadores/aura").json()
    assert {x["jugador_id"]: x["puntos"] for x in r} == {a: 0, b: sum(d["puntos"] for d in detalle)}
    assert client.get("/api/jugadores/aura?modalidad=bola9").json() == []
    assert client.get("/api/partidas/999/aura").status_code == 404


# ── A banda ───────────────────────────────────────────────────────────────────
# La foto de Gerard: una sola bola, con un directo a la tronera de abajo a la derecha (la 5)
FOTO = {"0": [0.5, 0.5], "3": [0.8, 0.8]}


def _ruta(bandas_blanca, entrada, mesa=FOTO):
    pj = _partida((2, []), (1, [3]), (2, []), tiros=[(1, mesa)])
    pj.tiros[0].bandas_blanca = bandas_blanca
    pj.tiros[0].entradas_json = json.dumps({"3": entrada} if entrada else {})
    return sum(p for _, _, p in _aura(pj, toca=3))


def test_a_banda_teniendo_el_directo_da_aura_aunque_no_haya_otra_bola():
    directo, blanca, bola, las_dos = _ruta(0, [0, 5]), _ruta(1, [0, 1]), _ruta(0, [1, 1]), _ruta(1, [1, 1])
    assert directo == 0 < blanca == bola < las_dos


def test_a_banda_sin_saber_la_tronera_tambien_cuenta():
    assert _ruta(1, None) == _ruta(1, [0, 1])


def test_a_banda_sin_directo_era_lo_que_tocaba():
    tapada = FOTO | {"9": [0.65, 0.65]}
    assert _ruta(1, [0, 1], tapada) == 0
