"""Carga de partidas con sus turnos y tiros, para lo que se calcula sobre la partida entera."""
from collections import defaultdict

from sqlmodel import Session, select

from app.logic_juego import PartidaJugada
from app.models import Partida, PartidaJugador, Tiro, Turno


def cargar_partidas(session: Session, partidas: list[Partida]) -> list[PartidaJugada]:
    ids = [p.id for p in partidas]
    equipos, turnos, tiros = defaultdict(dict), defaultdict(list), defaultdict(list)
    for pj in session.exec(select(PartidaJugador).where(PartidaJugador.partida_id.in_(ids))).all():
        equipos[pj.partida_id][pj.jugador_id] = pj.equipo
    for t in session.exec(select(Turno).where(Turno.partida_id.in_(ids), Turno.anulado == False)).all():
        turnos[t.partida_id].append(t)
    for t in session.exec(select(Tiro).where(Tiro.partida_id.in_(ids))).all():
        tiros[t.partida_id].append(t)
    return [PartidaJugada(p, equipos[p.id], turnos[p.id], tiros[p.id]) for p in partidas]
