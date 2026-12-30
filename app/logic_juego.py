"""Ataque y defensa de cada jugador.

Mirar solo las bolas metidas premia a quien siempre tira a meter. La defensa no hace falta
adivinarla: se ve en lo que saca el rival en la visita siguiente. Metidas y encajadas se miden
igual (bolas por visita a la mesa), así que restarlas dice cuánto aporta cada uno, juegue como
juegue.
"""
import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import groupby
from typing import Optional

from app.logic_punteria import DIFICIL, FACIL, ajustar, facilidad, probabilidad
from app.logic_tiros import emparejar
from app.models import Partida, Tiro, Turno

LISAS, RAYADAS = range(1, 8), range(9, 16)
BOLA9 = range(1, 10)
SUERTE = 2      # errores típicos: una diferencia menor puede ser casualidad


def bolas_propias(bolas: list[int], modalidad: str, grupo: Optional[str], gano: bool) -> int:
    """Bolas que cuentan para quien tira. La de la victoria (8 o 9) solo si gana con ella."""
    if modalidad == "bola9":
        n = sum(1 for b in bolas if 1 <= b <= 8)
        return n + 1 if gano and 9 in bolas else n
    if grupo == "lisas":
        n = sum(1 for b in bolas if b in LISAS)
    elif grupo == "rayadas":
        n = sum(1 for b in bolas if b in RAYADAS)
    else:   # aún sin grupo: cualquiera salvo la 8 y la blanca
        n = sum(1 for b in bolas if b in LISAS or b in RAYADAS)
    return n + 1 if gano and 8 in bolas else n


@dataclass
class PartidaJugada:
    partida: Partida
    equipos: dict[int, int]          # jugador → equipo
    turnos: list[Turno]
    tiros: list[Tiro] = field(default_factory=list)

    def __post_init__(self):
        self.turnos = sorted(self.turnos, key=lambda t: t.numero)

    def grupo(self, jugador_id: int) -> Optional[str]:
        return self.partida.equipo1_grupo if self.equipos.get(jugador_id) == 1 else self.partida.equipo2_grupo


@dataclass
class _Cuenta:
    metidas: list[int] = field(default_factory=list)      # bolas en cada visita
    encajadas: list[int] = field(default_factory=list)    # las del rival en la visita siguiente
    tiros: list[tuple[float, bool]] = field(default_factory=list)   # (probabilidad, metió)
    dejados: list[float] = field(default_factory=list)              # probabilidad que deja al rival
    bandas: Counter = field(default_factory=Counter)                # ver `_contar_bandas`


def visitas(pj: PartidaJugada) -> list[tuple[int, int]]:
    """(jugador, bolas propias) de cada vez que alguien va a la mesa, sin la del saque: ahí
    ni se elige tiro ni se puede defender."""
    res = []
    for jugador, turnos in groupby(pj.turnos, key=lambda t: t.jugador_id):
        turnos = list(turnos)
        gano = pj.partida.ganador_equipo == pj.equipos.get(jugador)
        bolas = sum(bolas_propias(t.bolas_metidas, pj.partida.modalidad, pj.grupo(jugador), gano) for t in turnos)
        res.append((jugador, bolas) if turnos[0].numero > 1 else None)
    return res


def _asigna_grupo(t: Turno) -> bool:
    bolas = t.bolas_metidas
    return bool(t.numero > 1 and t.falta_id is None and bolas
                and (all(b in LISAS for b in bolas) or all(b in RAYADAS for b in bolas)))


@dataclass
class TiroMedido:
    partida_id: int
    tiro: Tiro
    turno: Turno
    facil: float
    metio: bool
    legales: tuple[int, ...]      # a las que podía tirar


def _objetivo_bola9(pj: PartidaJugada, turno: Turno, en_mesa: set[int]) -> Optional[int]:
    """La más baja de la mesa, si coinciden lo que ve la cámara y lo apuntado. Si no, alguien se
    ha equivocado y no se sabe quién: None. La 9 metida con falta no está en `bolas_metidas`,
    así que sigue contando como en la mesa."""
    metidas = {b for t in pj.turnos if t.numero < turno.numero for b in t.bolas_metidas}
    apuntada = min(set(BOLA9) - metidas, default=None)
    return apuntada if apuntada == min(en_mesa & set(BOLA9), default=None) else None


def _metio_bola9(turno: Turno, objetivo: int) -> bool:
    """Tocando primero la más baja vale cualquiera que entre (combinación, carambola). Con falta
    solo cuenta la que había que tirar, como en bola 8, aunque sea la 9 y vuelva a la mesa."""
    if turno.falta_id is None:
        return any(b in BOLA9 for b in turno.bolas_metidas)
    return objetivo in turno.bolas_caidas


def medir_tiros(pj: PartidaJugada, faltas: dict[int, str]) -> list[TiroMedido]:
    """Tiros grabados con lo fácil que era meter una bola legal desde donde estaban."""
    if not pj.tiros:
        return []
    bola9 = pj.partida.modalidad == "bola9"
    por_id = {t.id: t for t in pj.turnos}
    parejas = emparejar(pj.tiros, pj.turnos, faltas)
    asignado_en = next((t.numero for t in pj.turnos if _asigna_grupo(t)), math.inf)
    res = []
    for tiro in pj.tiros:
        turno = por_id.get(parejas.get(tiro.id))
        if turno is None or turno.numero == 1:
            continue
        en_mesa = {int(n) for n in tiro.antes}
        if bola9:
            objetivo = _objetivo_bola9(pj, turno, en_mesa)
            if objetivo is None:
                continue
            legales, metio = {objetivo}, _metio_bola9(turno, objetivo)
        else:
            grupo = pj.grupo(turno.jugador_id) if turno.numero > asignado_en else None
            legales = {n for n in en_mesa if n in (LISAS if grupo == "lisas" else RAYADAS)} if grupo \
                else en_mesa - {0, 8}
            legales = legales or {8}
            metio = bool(legales & set(turno.bolas_metidas))
        legales = tuple(sorted(legales))
        f = facilidad(tiro.antes_json, legales)
        if f is not None:
            res.append(TiroMedido(pj.partida.id, tiro, turno, f, metio, legales))
    return sorted(res, key=lambda m: m.turno.numero)


def _contar_bandas(pj: PartidaJugada, faltas: dict[int, str]) -> dict[int, Counter]:
    """Tiros a banda por jugador.

    - blanca: tocó banda antes que la primera bola. Si luego no toca ninguna no se cuenta: no se
      distingue de fallar un tiro directo.
    - blanca_mete: de esos, los que metieron sin falta.
    - bola: metidas sin falta que dieron en banda antes de entrar. Solo las metidas: en un fallo no
      se sabe si iba a banda aposta.
    - seguidas: metidas sin falta que se siguieron hasta la tronera, para poder dar el porcentaje.
    """
    por_id = {t.id: t for t in pj.turnos}
    parejas = emparejar(pj.tiros, pj.turnos, faltas) if pj.tiros else {}
    res = defaultdict(Counter)
    for tiro in pj.tiros:
        turno = por_id.get(parejas.get(tiro.id))
        if turno is None or turno.numero == 1:
            continue
        c = res[turno.jugador_id]
        propias = bolas_propias(turno.bolas_metidas, pj.partida.modalidad, pj.grupo(turno.jugador_id),
                                pj.partida.ganador_equipo == pj.equipos.get(turno.jugador_id))
        limpio = turno.falta_id is None
        if tiro.bandas_blanca:
            c["blanca"] += 1
            c["blanca_mete"] += limpio and propias > 0
        if limpio:
            suyas = [b for n, (b, _) in tiro.entradas.items() if n in turno.bolas_metidas and bolas_propias(
                [n], pj.partida.modalidad, pj.grupo(turno.jugador_id), True)]
            c["seguidas"] += len(suyas)
            c["bola"] += sum(b > 0 for b in suyas)
    return res


def calcular(partidas: list[PartidaJugada], contar: set[int], faltas: dict[int, str]) -> dict:
    """Ataque y defensa por jugador en las partidas con id en `contar`. La curva de dificultad
    se ajusta con todas las de su modalidad: cuantos más tiros, más fiable, y no cambia al
    filtrar por fechas. Una por modalidad, porque en bola 9 solo hay una bola a la que tirar."""
    cuentas: dict[int, _Cuenta] = defaultdict(_Cuenta)
    medidos = [medir_tiros(pj, faltas) for pj in partidas]
    muestras = defaultdict(list)
    for pj, ms in zip(partidas, medidos):
        muestras[pj.partida.modalidad] += [(m.facil, m.metio) for m in ms]
    curvas = {modalidad: ajustar(ms) for modalidad, ms in muestras.items()}
    dificil = defensa = None

    for pj, ms in zip(partidas, medidos):
        if pj.partida.id not in contar:
            continue
        curva = curvas[pj.partida.modalidad]
        for jugador, n in _contar_bandas(pj, faltas).items():
            cuentas[jugador].bandas.update(n)
        vs = visitas(pj)
        for v, siguiente in zip(vs, vs[1:] + [None]):
            if v is None:
                continue
            cuentas[v[0]].metidas.append(v[1])
            if siguiente is not None:
                cuentas[v[0]].encajadas.append(siguiente[1])

        anterior = None
        for m in ms:
            p = probabilidad(m.facil, curva)
            cuentas[m.turno.jugador_id].tiros.append((p, m.metio))
            if m.metio and m.turno.falta_id is None and (dificil is None or p < dificil["prob"]):
                dificil = _record(m, p)
            # Lo que se encuentra el rival: su primer tiro tras cederle la mesa
            if (anterior is not None and anterior.turno.numero == m.turno.numero - 1
                    and anterior.turno.jugador_id != m.turno.jugador_id):
                cuentas[anterior.turno.jugador_id].dejados.append(p)
                if anterior.turno.falta_id is None and (defensa is None or p < defensa["prob"]):
                    defensa = _record(anterior, p)
            anterior = m

    return {
        "jugadores": [_resumen(j, c) for j, c in cuentas.items() if c.metidas],
        "tiro_dificil": dificil,
        "mejor_defensa": defensa,
    }


def _record(m: TiroMedido, p: float) -> dict:
    return {"jugador_id": m.turno.jugador_id, "partida_id": m.partida_id, "tiro_id": m.tiro.id,
            "turno": m.turno.numero, "prob": p}


def _resumen(jugador_id: int, c: _Cuenta) -> dict:
    ataque = round(statistics.fmean(c.metidas), 2)
    res = {"jugador_id": jugador_id, "visitas": len(c.metidas), "ataque": ataque,
           "encaja": None, "balance": None, "margen": None, "camara": None, "bandas": None}
    if c.bandas["blanca"] or c.bandas["seguidas"]:
        res["bandas"] = {k: c.bandas[k] for k in ("blanca", "blanca_mete", "bola", "seguidas")}
    if c.encajadas:
        res["encaja"] = round(statistics.fmean(c.encajadas), 2)
        res["balance"] = round(ataque - res["encaja"], 2)    # que cuadre con lo que se ve
        if min(len(c.metidas), len(c.encajadas)) > 1:
            res["margen"] = round(SUERTE * math.sqrt(statistics.variance(c.metidas) / len(c.metidas)
                                                     + statistics.variance(c.encajadas) / len(c.encajadas)), 2)
    if c.tiros:
        n = len(c.tiros)
        tramos = [[y for p, y in c.tiros if p >= FACIL], [y for p, y in c.tiros if DIFICIL <= p < FACIL],
                  [y for p, y in c.tiros if p < DIFICIL]]
        res["camara"] = {
            "tiros": n,
            "mete": sum(y for _, y in c.tiros) / n,
            "esperado": sum(p for p, _ in c.tiros) / n,
            "margen": SUERTE * math.sqrt(sum(p * (1 - p) for p, _ in c.tiros)) / n,
            "tramos": [[sum(t), len(t)] for t in tramos],      # fáciles, medios, difíciles
            "deja": sum(c.dejados) / len(c.dejados) if c.dejados else None,
            "dejados": len(c.dejados),
        }
    return res
