"""Rebotes de la blanca y de las bolas metidas, con recorridos inventados."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bolas import AGUJEROS  # noqa: E402
from contacto import Contacto, primer_contacto  # noqa: E402
from mesa import SALIDA_ALTO  # noqa: E402
from rebotes import Entrada, bandas_blanca, contar_rebotes, entradas  # noqa: E402
from tests.test_banda import _recorrido  # noqa: E402
from tests.test_contacto import tiro  # noqa: E402

ABAJO, DERECHA = SALIDA_ALTO - 55, 760 - 55


@pytest.mark.parametrize("paso", [6, 25, 70, 120])
@pytest.mark.parametrize("puntos, n", [
    ([(300, 500), (600, 900)], 0),
    ([(300, 500), (450, ABAJO), (600, 900)], 1),
    ([(300, 800), (500, ABAJO), (DERECHA, 1000), (500, 700)], 2),
    ([(300, 1100), (400, 900), (300, 700)], 0),      # cambia de sentido en medio: un choque
    ([(300, 1100), (55, 700)], 0),                    # acaba en la banda sin volver
])
def test_contar(puntos, n, paso):
    assert contar_rebotes(_recorrido(*puntos, paso=paso)) == n


def test_correr_pegada_a_la_banda_no_es_rebotar():
    assert contar_rebotes([(57 + 3 * (k % 2), 1200 - 20 * k) for k in range(50)]) == 0


def _contacto(puntos, bola, quitar=()):
    p = {i: np.array(q) for i, q in enumerate(puntos) if i not in quitar}
    return Contacto(3, pista=p, i_contacto=len(puntos)), {0: puntos[0], 3: bola}


def test_blanca_a_banda_antes_de_la_bola():
    r = _recorrido((370, 580), (480, ABAJO), (620, 960), paso=30)
    assert bandas_blanca(*_contacto(r, (633, 921))) == 1
    assert bandas_blanca(*_contacto(_recorrido((370, 580), (600, 890), paso=30), (633, 921))) == 0


def test_si_no_se_la_ve_un_rato_no_se_sabe():
    r = _recorrido((370, 580), (480, ABAJO), (620, 960), paso=30)
    assert bandas_blanca(*_contacto(r, (633, 921), quitar=range(8, 20))) is None


def test_sin_tocar_bola_no_cuenta():
    assert bandas_blanca(Contacto(None), {0: (1, 1)}) is None


def test_con_la_imagen_entera():
    """La foto de Gerard: la blanca va a la banda de abajo y sube a por la bola."""
    antes = {0: (370, 1000), 3: (600, 1000), 9: (200, 300)}
    fot, t = tiro(antes, [(0, 15, (12, 40), 10)])
    # ida hasta la banda, vuelta hasta la bola y la bola hacia arriba
    from tests.test_contacto import dibujar
    for i in range(25, len(fot)):
        k = i - 24
        q = (490 + 9 * min(k, 11), 1400 - 34 * min(k, 11))
        b = (600, 1000 - 25 * max(0, k - 10))
        fot[i] = dibujar(antes | {0: q, 3: b})
    c = primer_contacto(fot, t, antes, {3}, t_inicio=0.4)
    assert c.primera == 3 and bandas_blanca(c, antes) == 1


def _vistas(*recorridos):
    largo = max(map(len, recorridos)) + 10
    return [[r[i] for r in recorridos if i < len(r)] for i in range(largo)]


def test_directa_a_la_tronera():
    r = _recorrido((600, 1000), (690, 1390), paso=22)
    assert entradas(_vistas([(200, 300)] * 60, r), {3: (600, 1000)}, [3]) == {3: Entrada(0, 5)}


def test_a_banda_y_dentro():
    r = _recorrido((400, 900), (DERECHA, 560), (90, 70), paso=22)
    assert entradas(_vistas(r), {3: (400, 900)}, [3]) == {3: Entrada(1, 0)}


def test_dar_en_la_boca_no_es_a_banda():
    r = _recorrido((600, 900), (DERECHA, 1330), (690, 1400), paso=18)
    assert entradas(_vistas(r), {3: (600, 900)}, [3])[3].bandas == 0


def test_si_se_pierde_por_el_camino_no_se_sabe():
    r = _recorrido((600, 1000), (640, 1100), paso=22)
    assert entradas(_vistas(r), {3: (600, 1000)}, [3]) == {}


def test_hay_seis_troneras():
    assert len(AGUJEROS) == 6


def test_rozar_la_banda_corriendo_a_lo_largo_no_es_a_banda():
    # Vistos en los tiros 7 y 83: la roza a 4-8 grados de camino a la tronera
    assert contar_rebotes(_recorrido((85, 300), (57, 600), (85, 900), paso=25)) == 0


def test_la_blanca_perdida_lejos_de_la_bola_no_se_sabe():
    c, antes = _contacto(_recorrido((370, 580), (400, 640), paso=10), (633, 1100))
    assert bandas_blanca(c, antes) is None


def test_metida_que_sale_disparada():
    r = [(400, 900)] * 3 + _recorrido((400, 900), (690, 1390), paso=150)[1:]
    otra = [(330, 850)] * 40       # quieta, más cerca que la que sale
    e = entradas(_vistas(otra, r), {3: (400, 900), 9: (330, 850)}, [3], 3, np.array([0.5, 0.86]))
    assert e == {3: Entrada(0, 5)}


def test_metida_que_ya_estaba_en_la_boca():
    assert entradas(_vistas([(690, 1395)] * 4), {3: (690, 1395)}, [3]) == {3: Entrada(0, 5)}
