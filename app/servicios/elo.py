"""Servicio de Elo: lee las partidas terminadas y aplica `logic_elo`."""
from collections import defaultdict
from typing import Optional

from pydantic import BaseModel
from sqlmodel import Session, select

from app.logic_elo import INICIAL, MIN_PARTIDAS, Nivel, Resultado, Ventaja, calcular_elo, sugerir_ventaja
from app.models import Partida, PartidaJugador


class EloCambio(BaseModel):
    partida_id: int
    orden: int       # posición de la partida entre todas las que puntúan
    puntos: int
    cambio: int


class EloJugador(BaseModel):
    jugador_id: int
    puntos: int
    grupo: int               # los puntos solo se comparan dentro del mismo grupo
    provisional: bool        # aún con pocas partidas
    historial: list[EloCambio]


class VentajaSugerida(BaseModel):
    prob_equipo1: Optional[float] = None
    equipo: Optional[int] = None
    comodines: int = 0
    probs: list[float] = []
    faltan: list[int] = []
    min_partidas: int = MIN_PARTIDAS


def _resultados(session: Session) -> list[Resultado]:
    equipos: dict[int, dict[int, list[int]]] = defaultdict(lambda: {1: [], 2: []})
    for pj in session.exec(select(PartidaJugador).order_by(PartidaJugador.orden)).all():
        equipos[pj.partida_id][pj.equipo].append(pj.jugador_id)
    partidas = session.exec(
        select(Partida).where(Partida.estado == "finalizada", Partida.ganador_equipo.isnot(None))
        .order_by(Partida.fecha, Partida.id)
    ).all()
    return [
        Resultado(p.id, equipos[p.id][1], equipos[p.id][2], p.ganador_equipo, p.ventaja_equipo, p.ventaja_comodines)
        for p in partidas if equipos[p.id][1] and equipos[p.id][2]
    ]


def niveles(session: Session) -> dict[int, Nivel]:
    return calcular_elo(_resultados(session))


def ranking_elo(session: Session) -> list[EloJugador]:
    """De más a menos puntos, grupo a grupo."""
    resultados = _resultados(session)
    orden = {r.partida_id: i for i, r in enumerate(resultados)}
    return [
        EloJugador(jugador_id=n.jugador_id, puntos=round(n.puntos), grupo=n.grupo,
                   provisional=len(n.historial) < MIN_PARTIDAS, historial=_historial(n, orden))
        for n in sorted(calcular_elo(resultados).values(), key=lambda n: (n.grupo, -n.puntos))
    ]


def _historial(nivel: Nivel, orden: dict[int, int]) -> list[EloCambio]:
    """Con puntos enteros, y cambios que cuadran con ellos."""
    puntos = [INICIAL] + [round(c.puntos) for c in nivel.historial]
    return [EloCambio(partida_id=c.partida_id, orden=orden[c.partida_id], puntos=despues, cambio=despues - antes)
            for c, antes, despues in zip(nivel.historial, puntos, puntos[1:])]


def ventaja(session: Session, equipo1: list[int], equipo2: list[int]) -> VentajaSugerida:
    v: Ventaja = sugerir_ventaja(niveles(session), equipo1, equipo2)
    return VentajaSugerida(**vars(v))
