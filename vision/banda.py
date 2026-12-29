"""¿Llega alguna bola a una banda? Para la falta de banda: tras tocar bola legal, si no entra
ninguna, la blanca o cualquier otra tiene que tocar una banda.

Se siguen todas las bolas a HZ fotogramas por segundo y se mira cuánto se acercan a los bordes. Al rebotar, el
centro de una bola queda siempre a la misma distancia del borde de la mesa rectificada
(REBOTE_PX, medido en 217 rebotes: casi todos entre 49 y 65). Solo se afirma que no ha llegado ninguna si
todas las que se mueven se han visto de principio a fin, se quedan lejos de esa distancia y no
iban tan rápido como para haber ido y vuelto entre dos fotogramas.
Un rebote suave casi no se distingue de quedarse a un dedo: ante la duda, no se afirma nada.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from bolas import RADIO
from mesa import SALIDA_ALTO, SALIDA_ANCHO

HZ = 15.0
REBOTE_PX = 55.0
CERCA_PX = REBOTE_PX + 15.0   # a menos de 2 cm de la banda ya no se puede asegurar que no la toque
MOVIDA_PX = 10.0              # menos que esto es temblor de la imagen, no una bola que se mueve
EXTREMO_PX = 14.0             # para reconocer dónde empieza y acaba cada bola
HUECO_MAX = 6                 # fotogramas sin ver una bola antes de perderle la pista
ALCANCE_PX = 60.0             # lo que puede desviarse de su trayectoria en un fotograma (choques)
FRENAZO = 1.3                 # margen sobre la velocidad que traía una bola al dejar de verse

Punto = tuple[float, float]


@dataclass
class Banda:
    llega: bool | None            # False: seguro que ninguna; None: no se sabe
    cerca: float | None = None    # px del borde a los que ha pasado la que más se acerca


def al_borde(p: np.ndarray) -> np.ndarray:
    """Distancia de cada punto (x, y) al borde más cercano."""
    p = np.asarray(p, float).reshape(-1, 2)
    return np.min([p[:, 0], SALIDA_ANCHO - p[:, 0], p[:, 1], SALIDA_ALTO - p[:, 1]], axis=0)


class _Pista:
    """Recorrido de una bola: fotograma y posición cada vez que se la ve."""

    def __init__(self, i: int, p: np.ndarray):
        self.i, self.p = [i], [p]

    @property
    def velocidad(self) -> np.ndarray:
        k = -min(3, len(self.p))
        if len(self.p) < 2 or self.i[-1] - self.i[-2] > 2:
            return np.zeros(2)
        return (self.p[-1] - self.p[k]) / (self.i[-1] - self.i[k])

    @property
    def movida(self) -> bool:
        p = np.array(self.p)
        return bool(np.hypot(*(p - p[0]).T).max() >= MOVIDA_PX)

    def pudo_llegar(self) -> bool:
        """¿Le dio tiempo a ir a una banda y volver entre dos veces que se la ve?"""
        d = al_borde(self.p) - CERCA_PX
        for k in range(1, len(self.i)):
            dt = self.i[k] - self.i[k - 1]
            tramo = np.hypot(*(self.p[k] - self.p[k - 1])) / dt
            antes = np.hypot(*(self.p[k - 1] - self.p[k - 2])) / (self.i[k - 1] - self.i[k - 2]) if k >= 2 else tramo
            if d[k - 1] + d[k] <= FRENAZO * max(tramo, antes) * dt:
                return True
        return False


class Seguimiento:
    """Alimentar con las posiciones de las bolas de cada fotograma, en orden."""

    def __init__(self) -> None:
        self.n = 0
        self.vivas: list[_Pista] = []
        self.perdidas: list[_Pista] = []

    @property
    def pistas(self) -> list[_Pista]:
        return self.perdidas + self.vivas

    def nuevo(self, bolas: Iterable[Punto]) -> None:
        from scipy.optimize import linear_sum_assignment
        i, self.n = self.n, self.n + 1
        P = np.array(list(bolas), float).reshape(-1, 2)
        libres = set(range(len(P)))
        if self.vivas and len(P):
            C = np.full((len(self.vivas), len(P)), 1e6)
            for k, q in enumerate(self.vivas):
                dt, v = i - q.i[-1], q.velocidad
                quieta = np.hypot(*(P - q.p[-1]).T)
                sigue = np.hypot(*(P - q.p[-1] - v * dt).T)
                alcance = 12 + 0.9 * np.hypot(*v) * dt + (ALCANCE_PX if dt <= 2 else ALCANCE_PX / 2)
                ok = (sigue <= alcance) | (quieta <= 8)
                C[k] = np.where(ok, np.minimum(sigue, quieta + 4), 1e6)
            for k, j in zip(*linear_sum_assignment(C)):
                if C[k, j] < 1e5:
                    self.vivas[k].i.append(i)
                    self.vivas[k].p.append(P[j])
                    libres.discard(j)
        self.vivas += [_Pista(i, P[j]) for j in sorted(libres)]
        self.perdidas += [q for q in self.vivas if i - q.i[-1] > HUECO_MAX]
        self.vivas = [q for q in self.vivas if i - q.i[-1] <= HUECO_MAX]

    def cerca(self) -> float | None:
        """Lo más que se ha acercado a un borde una bola que se mueve."""
        d = [float(al_borde(q.p).min()) for q in self.pistas if q.movida]
        return min(d) if d else None

    def llega_alguna(self) -> bool:
        """¿Ya no se podrá asegurar que ninguna haya llegado?"""
        cerca = self.cerca()
        return cerca is not None and cerca <= CERCA_PX

    def juzgar(self, antes: dict[int, Punto], despues: dict[int, Punto]) -> Banda:
        """`antes` y `despues`: dónde estaba y dónde ha quedado cada bola que se ha movido."""
        cerca = self.cerca()
        if cerca is not None and cerca <= CERCA_PX:
            return Banda(True if cerca <= REBOTE_PX + 3 else None, round(cerca, 1))
        for n, fin in despues.items():
            if n not in antes or not any(self._es(q, antes[n] if n else None, fin) for q in self.pistas):
                return Banda(None, cerca and round(cerca, 1))
        return Banda(False, cerca and round(cerca, 1))

    def _es(self, q: _Pista, ini: Punto | None, fin: Punto) -> bool:
        """¿Esta pista lleva de `ini` a `fin` sin huecos por los que pudiera ir a la banda?
        Se empieza a mirar en el contacto: la blanca viene de otro sitio (`ini` None) y la
        bola tocada puede llevar ya un trecho."""
        lejos = 0.0 if ini is None else np.hypot(*(q.p[0] - ini))
        return (np.hypot(*(q.p[-1] - fin)) <= EXTREMO_PX and self.n - q.i[-1] <= HUECO_MAX
                and (lejos <= ALCANCE_PX if q.i[0] <= 2 else ini is not None and lejos <= EXTREMO_PX)
                and not q.pudo_llegar())
