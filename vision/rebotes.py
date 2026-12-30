"""En qué bandas da la blanca antes de tocar bola y por dónde entra cada bola metida.

La cuenta es la misma para las dos: en un recorrido, un rebote es acercarse a una banda y volver
a alejarse habiendo llegado a ella. Entre dos fotogramas una bola rápida puede ir y volver, así que
la distancia que se exige se afloja con lo que ha avanzado entre los dos. Un cambio de sentido
lejos de las bandas es un choque con otra bola, no un rebote.
Si el recorrido no se ha visto entero no se dice nada (None): 0 es seguro que ninguna.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from banda import EXTREMO_PX, REBOTE_PX, Punto, Seguimiento, _Pista
from bolas import AGUJEROS, RADIO
from contacto import Contacto
from mesa import SALIDA_ALTO, SALIDA_ANCHO

VUELVE_PX = 15.0        # lo que tiene que acercarse y luego alejarse
LLEGA_PX = REBOTE_PX + 12.0
BOCA_PX = 110.0         # dar en la boca de la tronera por la que entra no es ir a banda
ENTRA_PX = 48.0         # lo que se puede desviar del agujero la recta que traía al perderla
ULTIMA_PX = 260.0       # más lejos de la tronera que esto no se sabe por dónde entró
SALTO_MAX = 5           # fotogramas seguidos sin ver la blanca: pudo pasar de todo


@dataclass
class Entrada:
    bandas: int
    tronera: int         # índice en AGUJEROS: arriba izq., der., medio izq., der., abajo izq., der.


def contar_rebotes(p: Iterable[Punto], boca: Punto | None = None) -> int:
    p = np.asarray(list(p), float).reshape(-1, 2)
    if len(p) < 3:
        return 0
    total = 0
    for eje, largo in ((0, SALIDA_ANCHO), (1, SALIDA_ALTO)):
        for d in (p[:, eje], largo - p[:, eje]):
            total += sum(1 for k in _valles(d) if _llega(d, k)
                         and (boca is None or np.hypot(*(p[k] - boca)) > BOCA_PX))
    return total


def _valles(d: np.ndarray) -> list[int]:
    """Mínimos con al menos VUELVE_PX de bajada antes y de subida después."""
    res, alto, bajo = [], d[0], None
    for k, x in enumerate(d):
        if bajo is None:
            alto = max(alto, x)
            if alto - x >= VUELVE_PX:
                bajo = k
        elif x < d[bajo]:
            bajo = k
        elif x - d[bajo] >= VUELVE_PX:
            res.append(bajo)
            alto, bajo = x, None
    return res


def _llega(d: np.ndarray, k: int) -> bool:
    """¿Tocó la banda en ese mínimo? Entre dos fotogramas pudo bajar más: hasta donde se cortan
    la recta de ida y la de vuelta, que como mucho es medio paso."""
    paso = max(abs(d[k] - d[k - 1]), abs(d[k + 1] - d[k]) if k + 1 < len(d) else 0)
    return d[k] <= LLEGA_PX + paso / 2


def bandas_blanca(c: Contacto | None, antes: dict[int, Punto]) -> int | None:
    """Bandas que toca la blanca antes de la primera bola. None si no tocó ninguna o no se sabe."""
    if c is None or c.primera is None or not c.pista or c.primera not in antes:
        return None
    ks = sorted(k for k in c.pista if k < c.i_contacto)
    if len(ks) < 2 or max(np.diff(ks + [c.i_contacto])) > SALTO_MAX:
        return None
    p = [np.asarray(c.pista[k], float) for k in ks]
    bola = np.asarray(antes[c.primera], float)
    lejos = float(np.hypot(*(bola - p[-1])))
    if lejos > 2.5 * RADIO:       # el choque cayó entre dos fotogramas: hasta donde la tocó
        p.append(bola - (bola - p[-1]) * 2 * RADIO / lejos)
    return contar_rebotes(p)


def entradas(vistas: Iterable[Iterable[Punto]], antes: dict[int, Punto], metidas: Iterable[int]) -> dict[int, Entrada]:
    """`vistas`: posiciones de las bolas en cada fotograma desde el choque. Solo salen las metidas
    cuyo recorrido se ha visto desde su sitio hasta la tronera."""
    seg = Seguimiento()
    for v in vistas:
        seg.nuevo(v)
    res = {}
    for n in set(metidas) - {0}:
        if n not in antes:
            continue
        suyas = [q for q in seg.pistas if np.hypot(*(q.p[0] - antes[n])) <= EXTREMO_PX and q.movida]
        if len(suyas) == 1 and (e := _entrada(suyas[0])) is not None:
            res[n] = e
    return res


def _entrada(q: _Pista) -> Entrada | None:
    p = np.array(q.p)
    d = np.hypot(*(AGUJEROS - p[-1]).T)
    if d.min() <= 3 * RADIO:      # se la dejó de ver ya en la boca
        t = int(d.argmin())
    else:
        k = max(0, len(p) - 4)
        u = p[-1] - p[k]
        if np.hypot(*u) < 4:
            return None
        u = u / np.hypot(*u)
        w = AGUJEROS - p[-1]
        avance, desvio = w @ u, np.abs(w @ np.array([-u[1], u[0]]))
        ok = [i for i in range(len(AGUJEROS)) if 0 < avance[i] <= ULTIMA_PX and desvio[i] <= ENTRA_PX]
        if not ok:
            return None
        t = min(ok, key=lambda i: avance[i])
    return Entrada(contar_rebotes(p, AGUJEROS[t]), t)
