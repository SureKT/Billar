"""Servicio del entrenador: junta los datos de la DB y aplica `logic_entrenador`."""
from collections import defaultdict
from datetime import datetime
from typing import Optional

from pydantic import BaseModel
from sqlmodel import Session, select

from app.logic_entrenador import AREAS, analizar, siguiente_meta
from app.models import Falta, Partida, RetoResultado
from app.servicios.juego import cargar_partidas


class ResultadoReto(BaseModel):
    id: int
    fecha: datetime
    aciertos: int
    intentos: int


class RetoJugador(BaseModel):
    nombre: str
    como: str
    acierto: str
    intentos: int
    meta: int
    dominado: bool                     # ya los ha acertado todos alguna vez
    bolas: dict[int, tuple[float, float]]
    linea: list[tuple[float, float]]
    resultados: list[ResultadoReto]    # del más viejo al más nuevo


class AreaJugador(BaseModel):
    area: str
    nombre: str
    dato: str
    camara: bool
    estado: Optional[str] = None       # flojo | normal | fuerte; null sin datos suficientes
    veces: int = 0
    valor: Optional[float] = None
    grupo: Optional[float] = None      # el resto del grupo, o lo esperado en los tiros de la cámara
    reto: RetoJugador


class TiroRepetir(BaseModel):
    tiro_id: int
    partida_id: int
    turno: int
    prob: float
    bola: int
    bolas: dict[int, tuple[float, float]]


class EntrenadorResponse(BaseModel):
    partidas: int
    tiros: int                         # grabados por la cámara
    areas: list[AreaJugador]           # de la más floja a la más fuerte; al final, las que no se saben
    repetir: list[TiroRepetir]


def entrenador(session: Session, jugador_id: int) -> EntrenadorResponse:
    partidas = cargar_partidas(session, list(session.exec(select(Partida).where(Partida.estado == "finalizada")).all()))
    faltas = {f.id: f.nombre for f in session.exec(select(Falta)).all()}
    datos = analizar(partidas, faltas, jugador_id)
    resultados = defaultdict(list)
    for r in session.exec(select(RetoResultado).where(RetoResultado.jugador_id == jugador_id)
                          .order_by(RetoResultado.fecha, RetoResultado.id)).all():
        resultados[r.area].append(r)

    def fila(area: str, medido: dict) -> AreaJugador:
        a, hechos = AREAS[area], resultados[area]
        r = a.reto
        return AreaJugador(
            area=area, nombre=a.nombre, dato=a.dato, camara=a.camara,
            **{k: medido[k] for k in ("estado", "veces", "valor", "grupo") if k in medido},
            reto=RetoJugador(
                nombre=r.nombre, como=r.como, acierto=r.acierto, intentos=r.intentos,
                meta=siguiente_meta(r, [h.aciertos for h in hechos]),
                dominado=any(h.aciertos >= r.intentos for h in hechos),
                bolas={n: (x, y) for n, x, y in r.bolas}, linea=list(r.linea),
                resultados=[ResultadoReto(**h.model_dump(include={"id", "fecha", "aciertos", "intentos"}))
                            for h in hechos]))

    medidas = [fila(d["area"], d) for d in datos["areas"]]
    vistas = {a.area for a in medidas}
    return EntrenadorResponse(
        partidas=sum(jugador_id in pj.equipos for pj in partidas), tiros=datos["tiros"],
        areas=medidas + [fila(a, {}) for a in AREAS if a not in vistas], repetir=datos["repetir"])
