"""Entrenador: en qué flojea cada jugador y un reto para practicarlo.

Dos fuentes. Los turnos apuntados valen para todos; los tiros de la cámara, solo para quien los
tenga, y dicen además qué clase de tiro es. Los turnos se comparan con lo que hace el resto del
grupo (la defensa, con lo que sacan esos mismos rivales tras los demás) y los tiros con lo que se suele sacar desde esas mismas posiciones (logic_punteria).

Solo se da por claro lo que pasa de SUERTE errores típicos: con menos puede ser casualidad.
"""
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from typing import Optional

from app.logic_juego import LISAS, RAYADAS, SUERTE, PartidaJugada, TiroMedido, bolas_propias, medir_tiros, visitas
from app.logic_punteria import ANCHO, ALTO, FACIL, RADIO, TRONERAS, ajustar, directos, probabilidad

MUESTRA_MIN = 10       # veces en esa situación: con menos no se dice nada
CORTE_FINO = 40        # grados
LARGO = 450            # px de la mesa rectificada (1467 de largo): casi un tercio
REPETIR = 3            # tiros fallados que se proponen repetir


@dataclass(frozen=True)
class Reto:
    nombre: str
    como: str
    acierto: str
    meta: int                                  # la primera; luego sube con cada resultado
    intentos: int = 10
    bolas: tuple = ()                          # (número, x, y) en fracción del tapete
    linea: tuple = ()                          # recorrido que se dibuja, mismos ejes


@dataclass(frozen=True)
class Area:
    nombre: str
    dato: str                                  # qué cuenta el porcentaje
    reto: Reto
    menos_es_mejor: bool = False
    camara: bool = False


T0 = (TRONERAS[0][0] / ANCHO, TRONERAS[0][1] / ALTO)
T1 = (TRONERAS[1][0] / ANCHO, TRONERAS[1][1] / ALTO)

AREAS: dict[str, Area] = {
    "meter": Area("Primer tiro", "mete al llegar a la mesa", Reto(
        "Recto a la esquina", "Tiro recto de media distancia.", "entra la bola", 5,
        bolas=((0, .78, .39), (1, .5, .25)), linea=((.78, .39), (.5, .25), T0))),
    "bola_en_mano": Area("Bola en mano", "mete con bola en mano", Reto(
        "Tres con la mano", "Blanca donde quieras y a por las tres, en el orden que elijas.",
        "entran las tres sin fallar", 1, 5, bolas=((1, .25, .2), (2, .75, .3), (3, .5, .62)))),
    "continuidad": Area("Seguir metiendo", "mete otra después de meter", Reto(
        "Una y otra", "Mete la 1 pensando en dónde queda la blanca y remata la 2.",
        "entran las dos seguidas", 3, bolas=((0, .5, .45), (1, .25, .2), (2, .75, .2)),
        linea=((.5, .45), (.25, .2), T0))),
    "cierre": Area("Cerrar con la 8", "gana cuando solo le queda la 8", Reto(
        "La última", "La 8 en su punto y la blanca detrás de la línea de saque, donde quieras.",
        "entra la 8 y la blanca no", 3, bolas=((0, .3, .77), (8, .5, .25)),
        linea=((.3, .77), (.5, .25), T1))),
    "blanca": Area("Blanca dentro", "acaba con la blanca dentro", Reto(
        "Blanca clavada", "Tiro recto y corto, golpeando la blanca un poco por debajo del centro.",
        "entra la bola y la blanca se queda a menos de un palmo del choque", 4,
        bolas=((0, .48, .369), (1, .263, .198)), linea=((.48, .369), (.263, .198), T0)),
        menos_es_mejor=True),
    "contacto": Area("No tocar bola legal", "no da primero a una bola legal", Reto(
        "Tocar a banda", "La 8 tapa el camino: llega a la 1 dando antes en la banda.",
        "la blanca toca la 1 antes que la 8", 4, bolas=((0, .25, .75), (8, .25, .525), (1, .25, .3)),
        linea=((.25, .75), (.074, .525), (.25, .3))), menos_es_mejor=True),
    "saque": Area("Saque", "mete alguna al sacar", Reto(
        "Cinco saques", "Triángulo bien apretado y golpe de lleno a la primera bola.",
        "entra alguna y la blanca no", 2, 5)),
    "defensa": Area("Lo que deja al rival", "bolas saca luego el rival", Reto(
        "Vuelve a casa", "Roza la 1 y que la blanca regrese a la banda corta de abajo.",
        "la blanca acaba a menos de dos palmos de esa banda", 4, bolas=((0, .4, .7), (1, .5, .3)),
        linea=((.4, .7), (.447, .3), (.6, .034), (.62, .95))), menos_es_mejor=True),
    "corte": Area("Cortes finos", f"mete con más de {CORTE_FINO}° de corte", Reto(
        "Corte de 45°", "Apunta a dar a la bola de lado, sin fuerza.", "entra la bola", 4,
        bolas=((0, .26, .492), (1, .3, .2)), linea=((.26, .492), (.333, .222), T0)), camara=True),
    "largo": Area("Blanca lejos", "mete con la blanca lejos de la bola", Reto(
        "Recto largo", "Taco nivelado y golpe suave: que la bola llegue justa.", "entra la bola", 4,
        bolas=((0, .68, .58), (1, .21, .17)), linea=((.68, .58), (.21, .17), T0)), camara=True),
    "lejos": Area("Bola lejos de la tronera", "mete con la bola lejos de la tronera", Reto(
        "De punta a punta", "La blanca cerca y la bola a cruzar la mesa.", "entra la bola", 3,
        bolas=((0, .66, .724), (1, .55, .6)), linea=((.66, .724), (.55, .6), T0)), camara=True),
    "faciles": Area("Tiros fáciles", "mete de los que casi siempre entran", Reto(
        "Diez de diez", "Tiro fácil, con la misma rutina cada vez: mira, apunta, para y tira.",
        "entra la bola", 8, bolas=((0, .37, .225), (1, .2, .12)), linea=((.37, .225), (.2, .12), T0)),
        camara=True),
}

FALTAS_AREA = {"Blanca dentro (Scratch)": "blanca", "No toca objetivo legal": "contacto"}


def situaciones(pj: PartidaJugada, faltas: dict[int, str]) -> list[tuple[int, str, float]]:
    """(jugador, área, resultado) de cada vez que se dio la situación, según los turnos."""
    res = []
    modalidad = pj.partida.modalidad
    caidas: set[int] = set()
    for jugador, turnos in groupby(pj.turnos, key=lambda t: t.jugador_id):
        grupo, gano = pj.grupo(jugador), pj.partida.ganador_equipo == pj.equipos.get(jugador)
        suyas = {"lisas": LISAS, "rayadas": RAYADAS}.get(grupo)
        for i, t in enumerate(turnos):
            cometidas = {FALTAS_AREA.get(faltas.get(f)) for f in {*t.faltas_ids, t.falta_id}}
            res += [(jugador, area, float(area in cometidas)) for area in FALTAS_AREA.values()]
            if t.numero == 1:
                res.append((jugador, "saque", float(any(t.bolas_metidas))))
            else:
                mete = float(bolas_propias(t.bolas_metidas, modalidad, grupo, gano) > 0)
                res.append((jugador, "bola_en_mano" if t.bola_en_mano else "continuidad" if i else "meter", mete))
                if modalidad == "bola8" and suyas and caidas.issuperset(suyas):
                    res.append((jugador, "cierre", float(gano and 8 in t.bolas_metidas)))
            caidas.update(t.bolas_metidas)
    return res


def _defensa(partidas: list[PartidaJugada], jugador_id: int) -> Optional[dict]:
    """Lo que saca cada rival tras este jugador, contra lo que saca ese mismo rival tras los demás.
    Comparar con el grupo a secas culparía a quien juega siempre contra los que más meten."""
    tras_el, tras_otros = defaultdict(list), defaultdict(list)
    for pj in partidas:
        vs = visitas(pj)
        for v, sig in zip(vs, vs[1:]):
            if v and sig:
                (tras_el if v[0] == jugador_id else tras_otros)[sig[0]].append(sig[1])
    rivales = [r for r, bolas in tras_el.items() if len(tras_otros[r]) >= MUESTRA_MIN]
    bolas = [b for r in rivales for b in tras_el[r]]
    n = len(bolas)
    if n < MUESTRA_MIN:
        return None
    esperado = sum(len(tras_el[r]) * statistics.fmean(tras_otros[r]) for r in rivales) / n
    # Ruido de cada lado, rival a rival: el de los demás pesa según cuánto se usa su media
    varianza = sum((len(tras_el[r]) / n) ** 2 * statistics.variance(tras_otros[r]) / len(tras_otros[r])
                   for r in rivales) + statistics.variance(bolas) / n
    return _resumen("defensa", n, statistics.fmean(bolas), esperado, math.sqrt(varianza))


def _ruta(m: TiroMedido) -> Optional[tuple[int, int]]:
    """(bola, tronera) a la que se supone que iba: la más fácil, de la bola que tocó si se sabe."""
    tiros = directos(m.tiro.antes_json, m.legales)
    if m.tiro.toca_segura and m.tiro.toca in m.legales:
        tiros = {k: f for k, f in tiros.items() if k[0] == m.tiro.toca}
    return max(tiros, key=tiros.get) if tiros else None


def _medidas(posiciones: dict, bola: int, tronera: int) -> tuple[float, float, float]:
    """(grados de corte, distancia de la blanca al choque, distancia de la bola a la tronera)."""
    b, w = ((posiciones[str(n)][0] * ANCHO, posiciones[str(n)][1] * ALTO) for n in (bola, 0))
    t = TRONERAS[tronera]
    largo = math.dist(b, t) or 1.0
    ux, uy = (t[0] - b[0]) / largo, (t[1] - b[1]) / largo
    golpe = (b[0] - ux * 2 * RADIO, b[1] - uy * 2 * RADIO)
    hasta = math.dist(w, golpe) or 1.0
    coseno = ((golpe[0] - w[0]) * ux + (golpe[1] - w[1]) * uy) / hasta
    return math.degrees(math.acos(max(-1.0, min(1.0, coseno)))), hasta, largo


def clases(m: TiroMedido, p: float) -> list[str]:
    """Áreas de la cámara en las que entra un tiro. Ninguna si no tenía tiro directo."""
    ruta = _ruta(m)
    if ruta is None:
        return []
    corte, hasta, largo = _medidas(m.tiro.antes, *ruta)
    return [a for a, si in (("corte", corte >= CORTE_FINO), ("largo", hasta >= LARGO),
                            ("lejos", largo >= LARGO), ("faciles", p >= FACIL)) if si]


def _resumen(area: str, n: int, valor: float, grupo: float, error: float) -> dict:
    a = AREAS[area]
    z = (valor - grupo) / error if error > 0 else 0.0
    if a.menos_es_mejor:
        z = -z
    estado = "flojo" if z <= -SUERTE else "fuerte" if z >= SUERTE else "normal"
    return {"area": area, "veces": n, "valor": valor, "grupo": grupo, "z": z, "estado": estado}


def _por_turnos(area: str, suyos: list[float], resto: list[float]) -> Optional[dict]:
    n, m = len(suyos), len(resto)
    if min(n, m) < MUESTRA_MIN:
        return None
    valor, grupo = statistics.fmean(suyos), statistics.fmean(resto)
    p = (sum(suyos) + sum(resto)) / (n + m)
    error = math.sqrt(p * (1 - p) * (1 / n + 1 / m))
    return _resumen(area, n, valor, grupo, error)


def analizar(partidas: list[PartidaJugada], faltas: dict[int, str], jugador_id: int) -> dict:
    """Áreas del jugador, de la más floja a la más fuerte, y los fallos que merece la pena repetir."""
    suyos, resto = defaultdict(list), defaultdict(list)
    for pj in partidas:
        for jugador, area, y in situaciones(pj, faltas):
            (suyos if jugador == jugador_id else resto)[area].append(y)
    areas = [r for a in AREAS if a in suyos and (r := _por_turnos(a, suyos[a], resto[a]))]
    if defensa := _defensa(partidas, jugador_id):
        areas.append(defensa)

    medidos = [(pj, medir_tiros(pj, faltas)) for pj in partidas]
    muestras = defaultdict(list)
    for pj, ms in medidos:
        muestras[pj.partida.modalidad] += [(m.facil, m.metio) for m in ms]
    curvas = {modalidad: ajustar(ms) for modalidad, ms in muestras.items()}
    tiros, fallos = defaultdict(list), []
    for pj, ms in medidos:
        for m in ms:
            if m.turno.jugador_id != jugador_id:
                continue
            p = probabilidad(m.facil, curvas[pj.partida.modalidad])
            for a in clases(m, p):
                tiros[a].append((p, m.metio))
            if not m.metio and (ruta := _ruta(m)):
                fallos.append((m, p, ruta))
    for a, ts in tiros.items():
        n = len(ts)
        if n >= MUESTRA_MIN:
            areas.append(_resumen(a, n, sum(y for _, y in ts) / n, sum(p for p, _ in ts) / n,
                                  math.sqrt(sum(p * (1 - p) for p, _ in ts)) / n))
    areas.sort(key=lambda r: r["z"])

    # Los que más se escaparon: fallados siendo los más fáciles
    fallos.sort(key=lambda f: -f[1])
    repetir = [{"tiro_id": m.tiro.id, "partida_id": m.partida_id, "turno": m.turno.numero, "prob": p,
                "bola": bola, "bolas": m.tiro.antes} for m, p, (bola, _) in fallos[:REPETIR]]
    return {"areas": areas, "repetir": repetir, "tiros": sum(m.turno.jugador_id == jugador_id
                                                              for _, ms in medidos for m in ms)}


def siguiente_meta(reto: Reto, resultados: list[int]) -> int:
    """La meta sube a uno más que el resultado que la supera, y no baja. `resultados` en orden."""
    meta = reto.meta
    for aciertos in resultados:
        if aciertos >= meta:
            meta = min(aciertos + 1, reto.intentos)
    return meta
