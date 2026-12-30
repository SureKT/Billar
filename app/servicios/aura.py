"""Servicio de aura: junta los datos de la DB y aplica `logic_aura`."""
from typing import Optional

from pydantic import BaseModel
from sqlmodel import Session, select

from app.logic_aura import Aura, calcular_aura, ranking
from app.logic_fin import cierres
from app.models import Falta, Partida, Tiro
from app.servicios.juego import cargar_partidas


class AuraDetalle(BaseModel):
    jugador_id: int
    motivo: str
    puntos: int
    turno: Optional[int] = None
    tiro_id: Optional[int] = None    # el tiro que la dio, para ver su vídeo
    bola: Optional[int] = None
    bandas: int = 0                  # de la blanca antes de tocarla y de la bola antes de entrar


class AuraTiro(BaseModel):
    partida_id: int
    tiro_id: int
    turno: int
    bola: int
    bandas: int = 0
    puntos: int


class AuraJugador(BaseModel):
    jugador_id: int
    puntos: int
    titulo: str
    partidas: int                    # solo las grabadas
    mejor_tiro: Optional[AuraTiro] = None


def _calcular(session: Session, partidas: list[Partida]) -> list[tuple[int, list[int], list[Aura]]]:
    """Solo las terminadas y grabadas: en las demás no hay aura que medir."""
    grabadas = set(session.exec(select(Tiro.partida_id).where(Tiro.antes_json != "{}").distinct()).all())
    partidas = [p for p in partidas if p.estado == "finalizada" and p.id in grabadas]
    faltas = {f.id: f.nombre for f in session.exec(select(Falta)).all()}
    fin = cierres(session, partidas)
    return [(pj.partida.id, list(pj.equipos), calcular_aura(pj, faltas, fin.get(pj.partida.id)))
            for pj in cargar_partidas(session, partidas)]


def aura_partida(session: Session, partida: Partida) -> Optional[list[AuraDetalle]]:
    """None si la partida no tiene aura que enseñar (en curso o sin cámara)."""
    res = _calcular(session, [partida])
    return [AuraDetalle(**vars(a)) for a in res[0][2]] if res else None


def ranking_aura(session: Session, partidas: list[Partida]) -> list[AuraJugador]:
    return [AuraJugador(**r) for r in ranking(_calcular(session, partidas))]
