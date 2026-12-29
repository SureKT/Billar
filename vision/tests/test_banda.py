"""¿Llega alguna bola a banda?, con recorridos inventados (sin vídeo)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from banda import REBOTE_PX, Seguimiento  # noqa: E402
from mesa import SALIDA_ANCHO  # noqa: E402

QUIETAS = {3: (380, 400), 12: (REBOTE_PX, 900)}   # la 12 está pegada a la banda y no se mueve


def _recorrido(*puntos, paso):
    """Posiciones de una bola que va de punto en punto frenando poco a poco."""
    res = [np.array(puntos[0], float)]
    for a, b in zip(puntos, puntos[1:]):
        d = np.subtract(b, a)
        n = max(1, int(np.hypot(*d) / paso))
        res += [np.array(a) + d * k / n for k in range(1, n + 1)]
    return [tuple(p) for p in res]


def _juzgar(moviles: dict, ocultas=lambda n, i: False):
    s = Seguimiento()
    largo = max(map(len, moviles.values())) + 5
    for i in range(largo):
        pos = QUIETAS | {n: r[min(i, len(r) - 1)] for n, r in moviles.items()}
        s.nuevo([p for n, p in pos.items() if not ocultas(n, i)])
    antes = {n: r[0] for n, r in moviles.items()} | QUIETAS
    return s.juzgar(antes, {n: r[-1] for n, r in moviles.items()})


def test_tiro_flojo_que_no_llega():
    b = _juzgar({0: _recorrido((380, 900), (380, 700), paso=10), 5: _recorrido((400, 660), (500, 500), paso=8)})
    assert b.llega is False and b.cerca > 200


@pytest.mark.parametrize("hasta, llega", [(REBOTE_PX, True), (REBOTE_PX + 10, None), (REBOTE_PX + 30, False)])
def test_lo_cerca_que_se_queda(hasta, llega):
    """Tocarla, quedarse a un dedo (no se puede saber) o claramente antes."""
    fin = SALIDA_ANCHO - hasta
    assert _juzgar({0: _recorrido((400, 700), (fin, 720), paso=9)}).llega is llega


def test_rebote_rapido_entre_dos_fotogramas_no_es_falta():
    # Va y vuelve sin que ningún fotograma la pille a menos de 90 px del borde
    ida = [(600 - 0.1, 700), (670, 690), (600, 680), (530, 670), (460, 660)]
    assert _juzgar({0: [(460, 720), (530, 710)] + ida}).llega is None


def test_bola_que_se_pierde_de_vista_deja_la_duda():
    r = _recorrido((200, 700), (80, 700), (200, 610), paso=12)
    assert _juzgar({0: r}).llega is False
    assert _juzgar({0: r}, ocultas=lambda n, i: n == 0 and 8 <= i <= 13).llega is None   # le daba tiempo


def test_la_bola_tocada_ya_iba_rodando_al_empezar_a_mirar():
    s = Seguimiento()
    r = _recorrido((420, 640), (500, 500), paso=10)
    for p in r[2:] + r[-1:] * 5:
        s.nuevo([p, (380, 660)])
    assert s.juzgar({5: r[0], 0: (380, 900)}, {5: r[-1], 0: (380, 660)}).llega is False
