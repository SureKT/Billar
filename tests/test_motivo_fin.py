"""Cómo terminó la partida: `motivo_fin` en el detalle y en el listado."""
import pytest

from tests.test_api import client_fixture  # noqa: F401  (fixture `client`)
from tests.test_faltas_edicion import editar, falta, turno  # noqa: F401

LISAS = [1, 2, 3, 4, 5, 6, 7]


@pytest.fixture
def nueva(client):
    a, b = (client.post("/api/jugadores", json={"nombre": n}).json()["id"] for n in ("Ana", "Bea"))

    def crear(modalidad="bola8"):
        return client.post("/api/partidas", json={
            "modalidad": modalidad, "equipo1": {"jugador_ids": [a]}, "equipo2": {"jugador_ids": [b]},
            "primer_jugador_id": a}).json()["id"], a, b
    return crear


def fin(client, pid):
    """(texto, por_falta, ganador), comprobando que detalle y listado dicen lo mismo."""
    p = client.get(f"/api/partidas/{pid}").json()
    assert next(x for x in client.get("/api/partidas").json() if x["id"] == pid)["motivo_fin"] == p["motivo_fin"]
    m = p["motivo_fin"]
    return (m["texto"], m["por_falta"], p["ganador_equipo"]) if m else None


def test_en_curso_sin_motivo(client, nueva):
    pid, a, _ = nueva()
    turno(client, pid, a, [1])
    assert fin(client, pid) is None


def test_bola8_valida(client, nueva):
    pid, a, _ = nueva()
    turno(client, pid, a, [1])
    turno(client, pid, a, LISAS[1:])
    turno(client, pid, a, [8])
    assert fin(client, pid) == ("Bola 8 válida", False, 1)


def test_bola8_con_pendientes(client, nueva):
    pid, a, _ = nueva()
    turno(client, pid, a, [1])
    turno(client, pid, a, [2])
    turno(client, pid, a, [8])
    assert fin(client, pid) == ("Bola 8 ilegal", True, 2)


@pytest.mark.parametrize("bolas,nombre", [([8, 0], None), ([8], "Falta de banda"), ([8], "Tronera incorrecta")])
def test_bola8_sin_pendientes_pero_con_falta(client, nueva, falta, bolas, nombre):  # noqa: F811
    pid, a, _ = nueva()
    turno(client, pid, a, [1])
    turno(client, pid, a, LISAS[1:])
    turno(client, pid, a, bolas, [falta[nombre]] if nombre else [])
    assert fin(client, pid) == ("Bola 8 ilegal", True, 2)


@pytest.mark.parametrize("modalidad,bola", [("bola8", 8), ("bola9", 9)])
def test_golden_break(client, nueva, modalidad, bola):
    pid, a, _ = nueva(modalidad)
    turno(client, pid, a, [bola])
    assert fin(client, pid) == ("Golden Break", False, 1)


def test_bola8_y_blanca_en_el_saque(client, nueva):
    pid, a, _ = nueva()
    turno(client, pid, a, [8, 0])
    assert fin(client, pid) == ("Bola 8 ilegal", True, 2)


@pytest.mark.parametrize("modalidad", ["bola8", "bola9"])
def test_tres_faltas(client, nueva, falta, modalidad):  # noqa: F811
    pid, a, b = nueva(modalidad)
    for i in range(3):
        turno(client, pid, a, faltas=[falta["Falta de banda"]])
        if i < 2:
            turno(client, pid, b)
    assert fin(client, pid) == ("Tres faltas consecutivas", True, 2)


def test_bola8_tronera_incorrecta_sin_la_8(client, nueva, falta):  # noqa: F811
    pid, a, _ = nueva()
    turno(client, pid, a, faltas=[falta["Tronera incorrecta"]])
    assert fin(client, pid) == ("Tronera incorrecta", True, 2)


def test_bola9_valida_y_la_8_no_cuenta(client, nueva):
    pid, a, _ = nueva("bola9")
    turno(client, pid, a, [1])
    turno(client, pid, a, [8])
    assert fin(client, pid) is None
    turno(client, pid, a, [9])
    assert fin(client, pid) == ("Bola 9 válida", False, 1)


def test_bola9_respot_no_es_el_final(client, nueva):
    pid, a, b = nueva("bola9")
    turno(client, pid, a, [9, 0])
    turno(client, pid, b, [1])
    turno(client, pid, b, [9])
    assert fin(client, pid) == ("Bola 9 válida", False, 2)


def test_tercera_falta_metiendo_la_9(client, nueva, falta):  # noqa: F811
    pid, a, b = nueva("bola9")
    for bolas in ([], [], [9, 0]):
        turno(client, pid, a, bolas, [falta["Falta de banda"]])
        if not bolas:
            turno(client, pid, b)
    assert fin(client, pid) == ("Tres faltas consecutivas", True, 2)


def test_corregir_un_turno_anterior_cambia_el_motivo(client, nueva):
    """La partida acaba antes: los turnos que quedan detrás ya no cuentan."""
    pid, a, _ = nueva()
    turno(client, pid, a, [1])
    medio = turno(client, pid, a, LISAS[1:])
    turno(client, pid, a, [8])
    editar(client, pid, medio["id"], bolas_metidas=[2, 8], falta_ids=[])
    assert fin(client, pid) == ("Bola 8 ilegal", True, 2)


def test_deshacer_quita_el_motivo(client, nueva):
    pid, a, _ = nueva()
    turno(client, pid, a, [8])
    assert client.delete(f"/api/partidas/{pid}/turnos/ultimo").status_code < 300
    assert fin(client, pid) is None
