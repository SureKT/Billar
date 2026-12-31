"""Entrenador: puntos débiles, retos y resultados."""
import json

import pytest

from app.logic_entrenador import AREAS, LARGO, CORTE_FINO, _medidas, analizar, siguiente_meta, situaciones
from app.logic_punteria import FACIL, directos, probabilidad
from tests.test_api import _ids_jugadores, client_fixture  # noqa: F401  (fixture `client`)
from tests.test_juego import _partida

FALTAS = {1: "Blanca dentro (Scratch)", 2: "No toca objetivo legal"}


def _areas(partidas, jugador=1):
    return {a["area"]: a for a in analizar(partidas, FALTAS, jugador)["areas"]}


def test_cada_turno_va_a_su_situacion():
    pj = _partida((1, [1]), (2, []), (1, [2]), (1, [], 1), (2, [9]))
    pj.turnos[4].bola_en_mano = True
    r = [x for x in situaciones(pj, FALTAS) if x[1] not in ("blanca", "contacto")]
    assert r == [(1, "saque", 1), (2, "meter", 0), (1, "meter", 1), (1, "continuidad", 0), (2, "bola_en_mano", 1)]
    assert [x[2] for x in situaciones(pj, FALTAS) if x[1] == "blanca"] == [0, 0, 0, 1, 0]


def test_cierre_solo_cuando_queda_la_8():
    pj = _partida((2, []), (1, list(range(1, 7))), (1, [8]), ganador=2)
    assert not [x for x in situaciones(pj, FALTAS) if x[1] == "cierre"]
    pj = _partida((2, []), (1, list(range(1, 8))), (1, []), (2, []), (1, [8]))
    assert [x[2] for x in situaciones(pj, FALTAS) if x[1] == "cierre"] == [0, 1]


def test_punto_debil_primero_y_nada_con_pocos_datos():
    # El 1 nunca mete al llegar a la mesa; el 2, siempre
    una = [(1, []), (2, [9]), (2, []), (1, []), (2, [10]), (2, []), (1, [])]
    assert "meter" not in _areas([_partida(*una)])
    muchas = [_partida(*una, pid=i) for i in range(1, 11)]
    datos = analizar(muchas, FALTAS, 1)["areas"]
    assert (datos[0]["area"], datos[0]["estado"], datos[0]["valor"], datos[0]["grupo"]) == ("meter", "flojo", 0, 1)
    assert _areas(muchas, 2)["meter"]["estado"] == "fuerte"


def test_las_faltas_puntuan_al_reves():
    limpias = [_partida((2, []), (1, [], 1), (2, []), (1, [], 1), (2, []), pid=i) for i in range(1, 11)]
    assert _areas(limpias, 1)["blanca"]["estado"] == "flojo"
    assert _areas(limpias, 2)["blanca"]["estado"] == "fuerte"


def test_la_defensa_se_compara_rival_a_rival():
    # Solo juegan entre ellos: no hay con quién comparar lo que saca el 2
    solos = [_partida((2, []), (1, []), (2, [9, 10]), (1, []), (2, [11]), pid=i) for i in range(1, 11)]
    assert "defensa" not in _areas(solos)
    # Tras el 3, el mismo 2 no saca nada: el 1 le deja demasiado
    otros = [_partida((2, []), (3, []), (2, []), (3, []), (2, []), pid=i) for i in range(11, 21)]
    d = _areas(solos + otros)["defensa"]
    assert (d["valor"], d["grupo"], d["estado"]) == (1.5, 0, "flojo")


def test_tiros_de_la_camara_por_tipo_y_fallos_para_repetir():
    facil = {n: [x, y] for n, x, y in AREAS["faciles"].reto.bolas}
    pjs = [_partida((2, []), (1, []), (2, []), pid=i, tiros=[(1, facil)]) for i in range(1, 13)]
    r = analizar(pjs, FALTAS, 1)
    assert r["tiros"] == 12 and len(r["repetir"]) == 3
    assert r["repetir"][0]["bola"] == 1
    assert analizar(pjs, FALTAS, 2)["repetir"] == []


@pytest.mark.parametrize("area", [a for a, x in AREAS.items() if len(x.reto.linea) == 3 and a != "contacto"])
def test_el_tiro_dibujado_existe(area):
    """El recorrido que se pinta es un tiro directo de verdad, y del tipo que se practica."""
    reto = AREAS[area].reto
    pos = {str(n): [x, y] for n, x, y in reto.bolas}
    bola = next(n for n, x, y in reto.bolas if n)
    tronera = 1 if area == "cierre" else 0
    f = directos(json.dumps(pos), (bola,))[bola, tronera]
    corte, hasta, largo = _medidas(pos, bola, tronera)
    if area == "corte":
        assert corte >= CORTE_FINO
    if area == "largo":
        assert hasta >= LARGO
    if area == "lejos":
        assert largo >= LARGO
    if area == "faciles":
        assert probabilidad(f) >= FACIL


def test_la_meta_sube_al_superarla_y_no_baja():
    reto = AREAS["meter"].reto
    assert [siguiente_meta(reto, r) for r in ([], [4], [5], [7, 2], [10])] == [5, 5, 6, 8, 10]


def test_apuntar_y_deshacer_un_resultado(client):
    j = _ids_jugadores(client)[0]
    url = f"/api/entrenador/{j}"
    antes = client.get(url).json()
    assert len(antes["areas"]) == len(AREAS) and antes["areas"][0]["estado"] is None
    r = client.post(f"{url}/resultados", json={"area": "meter", "aciertos": 6})
    assert r.status_code == 201
    reto = next(a for a in client.get(url).json()["areas"] if a["area"] == "meter")["reto"]
    assert (reto["meta"], [x["aciertos"] for x in reto["resultados"]]) == (7, [6])
    assert client.delete(f"/api/entrenador/resultados/{r.json()['id']}").status_code == 204
    assert client.get(url).json() == antes
    assert client.post(f"{url}/resultados", json={"area": "meter", "aciertos": 11}).status_code == 422
    assert client.post(f"{url}/resultados", json={"area": "nada", "aciertos": 1}).status_code == 404
    assert client.get("/api/entrenador/999").status_code == 404


def test_borrar_un_jugador_borra_lo_que_practico(client):
    j = client.post("/api/jugadores", json={"nombre": "Nuevo"}).json()["id"]
    r = client.post(f"/api/entrenador/{j}/resultados", json={"area": "saque", "aciertos": 2}).json()
    assert client.delete(f"/api/jugadores/{j}").status_code == 204
    assert client.delete(f"/api/entrenador/resultados/{r['id']}").status_code == 404
