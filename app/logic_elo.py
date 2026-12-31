"""Nivel de cada jugador (Elo) y la ventaja que iguala una partida desigual.

Se recalcula siempre desde la primera partida: así, corregir o borrar una antigua lo arregla
todo sin guardar nada.

- Un solo Elo para bola 8 y bola 9: con las 95 partidas del grupo acierta más que uno por
  modalidad.
- Por parejas, el nivel del equipo es la media, y los dos suben o bajan lo mismo.
- Los puntos solo comparan a quien se ha cruzado, aunque sea a través de otros. Quien no, va
  en otro grupo.
"""
import math
from dataclasses import dataclass, field
from typing import Optional

INICIAL = 1000
# Cuánto mueve una partida. Entre 8 y 40 predice casi igual (probado con esas 95)
K = 24
# Con menos, los puntos dicen poco y no se sugiere ventaja
MIN_PARTIDAS = 5

# Un comodín es una bola en mano a elegir. En el grupo se mete el 67 % de los tiros con bola en
# mano y el 39 % de los demás; simulando partidas con eso, cada comodín vale unos 55 puntos, en
# las dos modalidades. Es una estimación: calibrar cuando haya partidas con ventaja.
PUNTOS_COMODIN = 55
MAX_COMODINES = 4


@dataclass
class Resultado:
    """Una partida terminada, con lo justo para puntuarla."""
    partida_id: int
    equipo1: list[int]
    equipo2: list[int]
    ganador: int
    ventaja_equipo: Optional[int] = None
    ventaja_comodines: int = 0


@dataclass
class Cambio:
    partida_id: int
    puntos: float    # después de la partida
    cambio: float


@dataclass
class Nivel:
    jugador_id: int
    puntos: float = INICIAL
    historial: list[Cambio] = field(default_factory=list)
    grupo: int = 0   # solo se comparan los del mismo; 0 es el más numeroso


@dataclass
class Ventaja:
    prob_equipo1: Optional[float] = None   # sin ventaja; None si no se pueden comparar
    equipo: Optional[int] = None           # a quién se le da
    comodines: int = 0
    probs: list[float] = field(default_factory=list)   # equipo 1, dándole 0, 1, 2… a `equipo`
    faltan: list[int] = field(default_factory=list)    # jugadores con pocas partidas


def esperado(puntos1: float, puntos2: float) -> float:
    """Probabilidad de que gane el primero."""
    return 1 / (1 + 10 ** ((puntos2 - puntos1) / 400))


def _extra(ventaja_equipo: Optional[int], comodines: int) -> float:
    """Lo que la ventaja suma al equipo 1 (o le resta, si es del rival)."""
    signo = {1: 1, 2: -1}.get(ventaja_equipo, 0)
    return signo * comodines * PUNTOS_COMODIN


def calcular_elo(resultados: list[Resultado]) -> dict[int, Nivel]:
    """Nivel de todos los que han jugado. `resultados`, en el orden en que se jugaron."""
    niveles: dict[int, Nivel] = {}
    padre: dict[int, int] = {}

    def raiz(j: int) -> int:
        while padre[j] != j:
            j = padre[j]
        return j

    for r in resultados:
        for j in r.equipo1 + r.equipo2:
            niveles.setdefault(j, Nivel(j))
            padre.setdefault(j, j)
            padre[raiz(j)] = raiz(r.equipo1[0])
        previsto = esperado(_media(niveles, r.equipo1) + _extra(r.ventaja_equipo, r.ventaja_comodines),
                            _media(niveles, r.equipo2))
        cambio = K * ((1 if r.ganador == 1 else 0) - previsto)
        for equipo, suma in ((r.equipo1, cambio), (r.equipo2, -cambio)):
            for j in equipo:
                niveles[j].puntos += suma
                niveles[j].historial.append(Cambio(r.partida_id, niveles[j].puntos, suma))

    grupos: dict[int, list[int]] = {}
    for j in niveles:
        grupos.setdefault(raiz(j), []).append(j)
    for i, miembros in enumerate(sorted(grupos.values(), key=lambda m: (-len(m), min(m)))):
        for j in miembros:
            niveles[j].grupo = i
    return niveles


def _media(niveles: dict[int, Nivel], equipo: list[int]) -> float:
    return sum(niveles[j].puntos for j in equipo) / len(equipo)


def sugerir_ventaja(niveles: dict[int, Nivel], equipo1: list[int], equipo2: list[int]) -> Ventaja:
    todos = equipo1 + equipo2
    faltan = [j for j in todos if j not in niveles or len(niveles[j].historial) < MIN_PARTIDAS]
    if faltan:
        return Ventaja(faltan=faltan)
    if len({niveles[j].grupo for j in todos}) > 1:
        return Ventaja()

    p1, p2 = _media(niveles, equipo1), _media(niveles, equipo2)
    flojo = 1 if p1 < p2 else 2
    comodines = min(MAX_COMODINES, math.floor(abs(p1 - p2) / PUNTOS_COMODIN + 0.5))
    return Ventaja(
        prob_equipo1=esperado(p1, p2),
        equipo=flojo,
        comodines=comodines,
        probs=[esperado(p1 + _extra(flojo, n), p2) for n in range(MAX_COMODINES + 1)],
    )
