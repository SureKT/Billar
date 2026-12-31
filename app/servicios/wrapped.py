"""Servicio del Wrapped: junta los datos del año y aplica `logic_wrapped`."""
from datetime import datetime, timedelta
from typing import Optional

from pydantic import BaseModel
from sqlmodel import Session, select

from app import logic_wrapped as lw
from app.logic_fin import cierres
from app.models import Falta, Jugador, Partida, Tiro
from app.servicios.aura import ranking_aura
from app.servicios.juego import cargar_partidas


class Cruce(BaseModel):
    jugador_id: int
    ganadas: int
    jugadas: int


class Marca(BaseModel):
    valor: int
    partida_id: int
    fecha: datetime


class FaltaTop(BaseModel):
    nombre: str
    veces: int


class TiroAnio(BaseModel):
    jugador_id: int
    partida_id: int
    fecha: datetime
    turno: int
    bola: int
    bandas: int
    puntos: int
    clip: Optional[str] = None    # URL del vídeo


class Personaje(BaseModel):
    titulo: str
    emoji: str
    frase: str


class WrappedJugador(BaseModel):
    jugador_id: int
    nombre: str
    color: Optional[str] = None
    partidas: int
    victorias: int
    minutos: int
    noches: int
    bolas: int
    racha: Optional[Marca] = None
    visita: Optional[Marca] = None
    victima: Optional[Cruce] = None
    bestia_negra: Optional[Cruce] = None
    pareja: Optional[Cruce] = None
    faltas: int
    falta_top: Optional[FaltaTop] = None
    perdidas_8: int
    tiro: Optional[TiroAnio] = None
    personaje: Personaje


class Premio(BaseModel):
    titulo: str
    emoji: str
    jugadores: list[int]
    valor: str


class Pique(BaseModel):
    jugador_id: int
    rival_id: int
    ganadas: int
    perdidas: int


class Noche(BaseModel):
    fecha: datetime
    partidas: int


class WrappedGrupo(BaseModel):
    partidas: int
    minutos: int
    bolas: int
    noches: int
    faltas: int
    noche_top: Noche
    pique: Optional[Pique] = None
    premios: list[Premio]
    tiro: Optional[TiroAnio] = None


class Fuera(BaseModel):
    jugador_id: int
    nombre: str
    color: Optional[str] = None


class Wrapped(BaseModel):
    anio: int
    fuera: list[Fuera] = []                  # jugaron ese año, pero se ha elegido que no salgan
    jugadores: list[WrappedJugador]          # de más a menos partidas
    grupo: Optional[WrappedGrupo] = None     # null si ese año no se jugó


def _minutos(d: timedelta) -> int:
    return round(d.total_seconds() / 60)


def _tiros(session: Session, partidas: list[Partida]) -> dict[int, TiroAnio]:
    """El tiro con más aura de cada uno. Solo hay en las partidas que grabó la cámara."""
    fechas = {p.id: p.fecha for p in partidas}
    res = {}
    for a in ranking_aura(session, partidas):
        if a.mejor_tiro:
            t = a.mejor_tiro
            tiro = session.get(Tiro, t.tiro_id)
            res[a.jugador_id] = TiroAnio(
                jugador_id=a.jugador_id, partida_id=t.partida_id, fecha=fechas[t.partida_id], turno=t.turno,
                bola=t.bola, bandas=t.bandas, puntos=t.puntos,
                clip=f"/api/tiros/{tiro.id}/clip" if tiro.clip else None)
    return res


def wrapped(session: Session, anio: int) -> Wrapped:
    desde, hasta = lw.limites(anio)
    partidas = list(session.exec(
        select(Partida).where(Partida.estado == "finalizada", Partida.ganador_equipo.isnot(None),
                              Partida.fecha >= desde, Partida.fecha < hasta)
        .order_by(Partida.fecha, Partida.id)
    ).all())
    quien = {j.id: j for j in session.exec(select(Jugador)).all()}
    jugadas = cargar_partidas(session, partidas)
    jugaron = {j for pj in jugadas for j in pj.equipos}
    fuera = [Fuera(jugador_id=j.id, nombre=j.nombre, color=j.color)
             for j in sorted(quien.values(), key=lambda j: j.nombre) if j.id in jugaron and not j.en_wrapped]
    # Solo las partidas entre los que salen: así los totales, los cruces y los premios cuadran
    quitar = {f.jugador_id for f in fuera}
    jugadas = [pj for pj in jugadas if not quitar & pj.equipos.keys()]
    partidas = [pj.partida for pj in jugadas]
    if not partidas:
        return Wrapped(anio=anio, fuera=fuera, jugadores=[])

    faltas = {f.id: f.nombre for f in session.exec(select(Falta)).all()}
    cuentas = lw.contar(jugadas, faltas, cierres(session, partidas))
    tiros = _tiros(session, partidas)
    personaje = lw.personajes(cuentas)

    def jugador(c: lw.Cuenta) -> WrappedJugador:
        top = c.faltas.most_common(1)
        return WrappedJugador(
            jugador_id=c.jugador_id, nombre=quien[c.jugador_id].nombre, color=quien[c.jugador_id].color,
            partidas=c.partidas, victorias=c.victorias, minutos=_minutos(c.duracion),
            noches=len(c.noches), bolas=c.bolas,
            racha=_de(Marca, c.racha), visita=_de(Marca, c.visita),
            victima=_de(Cruce, lw.victima(c)), bestia_negra=_de(Cruce, lw.bestia_negra(c)),
            pareja=_de(Cruce, lw.mejor_pareja(c)),
            faltas=c.con_falta, falta_top=FaltaTop(nombre=top[0][0], veces=top[0][1]) if top else None,
            perdidas_8=c.perdidas_8, tiro=tiros.get(c.jugador_id),
            personaje=_de(Personaje, personaje[c.jugador_id]),
        )

    noches = lw.noches(jugadas)
    larga = max(noches, key=len)
    pique = lw.pique(cuentas)
    return Wrapped(
        anio=anio,
        fuera=fuera,
        jugadores=[jugador(c) for c in sorted(cuentas.values(), key=lambda c: (-c.partidas, -c.victorias))
                   if c.jugador_id in quien],
        grupo=WrappedGrupo(
            partidas=len(jugadas), minutos=_minutos(sum((lw.duracion(pj) for pj in jugadas), timedelta())),
            bolas=sum(c.bolas for c in cuentas.values()), noches=len(noches),
            faltas=sum(c.con_falta for c in cuentas.values()),
            noche_top=Noche(fecha=larga[0].partida.fecha, partidas=len(larga)),
            pique=Pique(jugador_id=pique[0], rival_id=pique[1].jugador_id, ganadas=pique[1].ganadas,
                        perdidas=pique[1].jugadas - pique[1].ganadas) if pique else None,
            premios=[_de(Premio, p) for p in lw.premios(cuentas)],
            tiro=max(tiros.values(), key=lambda t: t.puntos, default=None),
        ),
    )


def _de(modelo, dato):
    return modelo(**vars(dato)) if dato else None
