"""Lo difícil que es un tiro, mirando solo dónde están las bolas antes de tirar.

No se sabe a qué tronera iba el jugador: con un rebote o una defensa ni viendo el vídeo se
sabe. Por eso no se pregunta «¿falló lo que quería?», sino «¿qué se suele sacar desde esta
posición?», como el gol esperado en fútbol. Vale igual para juzgar el tiro propio que lo que
se le deja al rival.
"""
import json
import math
from functools import lru_cache

# Mesa rectificada en la que mide la cámara (vision/mesa.py y vision/bolas.py), en px.
ANCHO, ALTO = 760.0, 1467.0
RADIO = 20.4
COJIN = 36
TRONERAS = [(28, 28), (ANCHO - 28, 28), (5, ALTO / 2), (ANCHO - 5, ALTO / 2),
            (28, ALTO - 28), (ANCHO - 28, ALTO - 28)]
MEDIAS = (2, 3)
CORTE_MIN = 0.2      # coseno del ángulo de corte: más fino que ~78° no se juega
FRENTE_MEDIA = 0.45  # a la tronera del medio solo se entra de frente
CERCA = 60           # px: pegada a la boca ya no se vuelve más fácil
HUECO = 2 * RADIO * 0.97
OPCIONES = 3         # tener alternativas también facilita el turno

# Curva dificultad → probabilidad, medida en los primeros 114 tiros grabados, de bola 8. Es el
# punto de partida, también en bola 9 (ahí sin comprobar con tiros reales): `ajustar` la va
# corrigiendo por modalidad con los que haya, y pesa como PESO_PREVIO tiros.
CURVA = (-3.34, 1.44)
PESO_PREVIO = 20

FACIL, DIFICIL = 0.70, 0.45


def _dist_segmento(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy or 1e-9)
    t = max(0.0, min(1.0, t))
    return math.dist(p, (a[0] + dx * t, a[1] + dy * t))


def facilidad(posiciones_json: str, legales: tuple[int, ...]) -> float | None:
    """Margen de error de los mejores tiros directos que hay (0 = ninguno). None sin blanca."""
    tiros = _margenes(posiciones_json, legales)
    if tiros is None:
        return None
    return math.log(1 + sum(sorted(tiros.values(), reverse=True)[:OPCIONES]))


def directos(posiciones_json: str, legales: tuple[int, ...]) -> dict[tuple[int, int], float]:
    """{(bola, tronera): facilidad} de cada tiro directo por separado."""
    return {tiro: math.log(1 + m) for tiro, m in (_margenes(posiciones_json, legales) or {}).items()}


@lru_cache(maxsize=20_000)
def _margenes(posiciones_json: str, legales: tuple[int, ...]) -> dict[tuple[int, int], float] | None:
    """{(bola, tronera): margen de error} de los tiros directos. None sin blanca.

    Para cada bola legal y tronera: cuánto se puede desviar el golpe y que aun así entre.
    Baja con las dos distancias y con el corte; si hay una bola en medio, no cuenta.
    """
    bolas = {int(n): (x * ANCHO, y * ALTO) for n, (x, y) in json.loads(posiciones_json or "{}").items()}
    blanca = bolas.get(0)
    if blanca is None:
        return None
    margenes = {}
    for n in legales:
        if n not in bolas:
            continue
        bola = bolas[n]
        resto = [p for m, p in bolas.items() if m not in (0, n)]
        for i, tronera in enumerate(TRONERAS):
            largo = max(math.dist(bola, tronera), 1.0)
            ux, uy = (tronera[0] - bola[0]) / largo, (tronera[1] - bola[1]) / largo
            # Donde tiene que estar la blanca al chocar
            golpe = (bola[0] - ux * 2 * RADIO, bola[1] - uy * 2 * RADIO)
            borde = COJIN + RADIO * 0.6
            if not (borde < golpe[0] < ANCHO - borde and borde < golpe[1] < ALTO - borde):
                continue
            hasta = max(math.dist(blanca, golpe), 1.0)
            corte = ((golpe[0] - blanca[0]) * ux + (golpe[1] - blanca[1]) * uy) / hasta
            if corte <= CORTE_MIN or (i in MEDIAS and abs(ux) < FRENTE_MEDIA):
                continue
            if any(_dist_segmento(p, bola, tronera) < HUECO or _dist_segmento(p, blanca, golpe) < HUECO
                   for p in resto):
                continue
            margenes[n, i] = 1e6 * corte / (hasta * max(largo, CERCA))
    return margenes


def probabilidad(f: float, curva: tuple[float, float] = CURVA) -> float:
    return 1 / (1 + math.exp(-(curva[0] + curva[1] * f)))


def _error(datos: list[tuple[float, float, float]], a: float, b: float) -> float:
    """Lo mal que explica la curva los datos (menos logaritmo de la verosimilitud)."""
    total = 0.0
    for f, y, peso in datos:
        z = a + b * f
        total += peso * (max(z, 0.0) + math.log1p(math.exp(-abs(z))) - y * z)
    return total


def ajustar(muestras: list[tuple[float, bool]]) -> tuple[float, float]:
    """Curva logística de (facilidad, ¿metió?). Así «esperado» es siempre lo que saca el
    grupo de media desde ahí, sin recalibrar a mano al ir teniendo más tiros."""
    if not muestras:
        return CURVA
    a, b = CURVA
    # El punto de partida entra como tiros ficticios repartidos por la curva original
    previos = [(f, probabilidad(f), PESO_PREVIO / 5) for f in (1.0, 1.8, 2.5, 3.2, 4.0)]
    datos = [(f, float(y), 1.0) for f, y in muestras] + previos
    error = _error(datos, a, b)
    for _ in range(25):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for f, y, peso in datos:
            p = probabilidad(f, (a, b))
            e, w = peso * (y - p), peso * p * (1 - p)
            g0 += e; g1 += e * f
            h00 += w; h01 += w * f; h11 += w * f * f
        det = h00 * h11 - h01 * h01
        if det < 1e-9:
            break
        da, db = (h11 * g0 - h01 * g1) / det, (h00 * g1 - h01 * g0) / det
        # Con datos lejos de la curva de partida, el paso entero se pasa de largo y diverge
        while (nuevo := _error(datos, a + da, b + db)) > error + 1e-9 and abs(da) + abs(db) > 1e-6:
            da, db = da / 2, db / 2
        a, b, error = a + da, b + db, nuevo
        if abs(da) + abs(db) < 1e-6:
            break
    return a, b
