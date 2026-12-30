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

from banda import EXTREMO_PX, REBOTE_PX, Punto
from bolas import AGUJEROS, RADIO
from contacto import LENTA_PX, VEL_MAX_PX, Contacto, _rebote
from mesa import SALIDA_ALTO, SALIDA_ANCHO

VUELVE_PX = 15.0        # lo que tiene que acercarse y luego alejarse
LLEGA_PX = REBOTE_PX + 12.0
BOCA_PX = 130.0         # dar en la boca de la tronera por la que entra no es ir a banda
ANGULO_MIN = 12.0       # grados con la banda
TRAMO_PX = 120.0        # en qué trozo de recorrido se mide
CERCA_PX = 75.0         # a menos de esto del agujero, la que desaparece ha caído en él
CONO = 0.4              # coseno de lo que puede desviarse de donde la empujan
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
            total += sum(1 for k in _valles(d) if _llega(d, k) and _de_frente(d, p[:, 1 - eje], k)
                         and (boca is None or np.hypot(*(p[k] - boca)) > BOCA_PX))
    return total


def _de_frente(d: np.ndarray, largo: np.ndarray, k: int) -> bool:
    """Una bola que corre casi paralela a la banda y la roza va directa, no a banda."""
    def angulo(lado: range) -> float:
        lejos = next((i for i in lado if np.hypot(d[i] - d[k], largo[i] - largo[k]) >= TRAMO_PX), lado[-1])
        return np.degrees(np.arctan2(d[lejos] - d[k], abs(largo[lejos] - largo[k])))
    return max(angulo(range(k - 1, -1, -1)), angulo(range(k + 1, len(d)))) >= ANGULO_MIN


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
    paso = float(np.hypot(*(p[-1] - p[-2]))) / (ks[-1] - ks[-2])
    if lejos > 2 * RADIO + 1.5 * max(paso, 20) * (c.i_contacto - ks[-1] + 1):
        return None               # se perdió antes: lo que falta no se sabe
    if lejos > 2.5 * RADIO:       # el choque cayó entre dos fotogramas: hasta donde la tocó
        p.append(bola - (bola - p[-1]) * 2 * RADIO / lejos)
    return contar_rebotes(p)


def hacia_donde(c: Contacto, antes: dict[int, Punto]) -> np.ndarray | None:
    """Dirección en la que sale la primera bola: de la blanca a ella en el momento del choque."""
    ks = [k for k in c.pista if k < c.i_contacto]
    if not ks or c.primera not in antes:
        return None
    u = np.asarray(antes[c.primera], float) - c.pista[max(ks)]
    # Con la blanca aún lejos no se sabe por qué lado le da, y puede haber ido antes a banda
    return u / np.hypot(*u) if RADIO < np.hypot(*u) <= 6 * RADIO else None


def entradas(vistas: Iterable[Iterable[Punto]], antes: dict[int, Punto], metidas: Iterable[int],
             primera: int | None = None, empuje: np.ndarray | None = None) -> dict[int, Entrada]:
    """`vistas`: posiciones de las bolas, sin la blanca, en cada fotograma desde el choque. Solo
    salen las metidas cuyo recorrido se ha visto desde su sitio hasta la tronera. `empuje`: hacia
    dónde manda la blanca a la `primera` que toca."""
    vistas = [np.array(list(v), float).reshape(-1, 2) for v in vistas]
    res = {}
    for n in set(metidas) - {0}:
        if n not in antes:
            continue
        if all(len(P) and np.hypot(*(P - antes[n]).T).min() <= EXTREMO_PX for P in vistas[-5:]):
            continue              # sigue ahí: los números estaban cambiados
        quietas = [p for m, p in antes.items() if m not in (0, n)]
        if (e := _entrada(seguir(vistas, antes[n], quietas, empuje if n == primera else None))) is not None:
            res[n] = e
    return res


def seguir(vistas: list[np.ndarray], sitio: Punto, quietas: list[Punto],
           empuje: np.ndarray | None = None) -> dict[int, np.ndarray]:
    """Fotograma → posición de la bola que estaba en `sitio`, hasta que se la deja de ver. Al salir
    puede dar un salto grande: se busca lejos, pero hacia donde la empujan y no donde ya había otra."""
    sitio = np.asarray(sitio, float)
    pista: dict[int, np.ndarray] = {}
    v, ultimo = None, None
    en_boca = np.hypot(*(AGUJEROS - sitio).T).min() <= CERCA_PX
    for i, P in enumerate(vistas):
        if ultimo is None:
            aqui = P[np.hypot(*(P - sitio).T) <= EXTREMO_PX]
            if len(aqui):
                pista[i], ultimo = aqui[0], i
                continue
            pista[i - 1], ultimo = sitio, i - 1      # ya había salido
        dt = i - ultimo
        if dt > SALTO_MAX + 1 or dt >= 3 and _entrada(pista) is not None:   # ya ha entrado
            break
        if not len(P):
            continue
        # Solo al salir de su sitio: en la boca va lenta y saltaría a la mano o a otra bola
        quieta = np.hypot(*(pista[ultimo] - sitio)) <= EXTREMO_PX
        lenta = quieta and not en_boca and (v is None or np.hypot(*v) < LENTA_PX / 2)
        previsto = _rebote(pista[ultimo] + (v * dt if v is not None else 0))
        d = np.hypot(*(P - previsto).T)
        ok = d <= (VEL_MAX_PX * dt if lenta else 60 + 0.7 * (0 if v is None else np.hypot(*v)) * dt)
        salto = P - pista[ultimo]
        largo = np.hypot(*salto.T)
        for q in quietas:
            ok &= (np.hypot(*(P - q).T) > 10) | (d <= 10)
        if empuje is not None and np.hypot(*(pista[ultimo] - sitio)) <= EXTREMO_PX:
            ok &= (largo <= EXTREMO_PX) | (salto @ empuje >= CONO * largo)
        if not ok.any():
            continue
        k = int(np.argmin(np.where(ok, d, np.inf)))
        v, ultimo = (P[k] - pista[ultimo]) / dt, i
        pista[i] = P[k]
    return pista


def _entrada(pista: dict[int, np.ndarray]) -> Entrada | None:
    if not pista:
        return None
    ks = sorted(pista)
    p = np.array([pista[k] for k in ks])
    d = np.hypot(*(AGUJEROS - p[-1]).T)
    if d.min() <= CERCA_PX:      # se la dejó de ver ya en la boca
        t = int(d.argmin())
    else:
        k = max(0, len(p) - 3)
        u = p[-1] - p[k]
        paso = np.hypot(*u) / max(1, ks[-1] - ks[k])
        if paso < 2:
            return None
        u = u / np.hypot(*u)
        w = AGUJEROS - p[-1]
        avance, desvio = w @ u, np.abs(w @ np.array([-u[1], u[0]]))
        alcance = max(ULTIMA_PX, 3 * paso)
        ok = [i for i in range(len(AGUJEROS)) if 0 < avance[i] <= alcance and desvio[i] <= ENTRA_PX]
        if not ok:
            return None
        t = min(ok, key=lambda i: avance[i])
    return Entrada(contar_rebotes(p, AGUJEROS[t]), t)
