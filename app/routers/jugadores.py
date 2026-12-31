from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from pydantic import BaseModel

from app.logic_juego import calcular
from app.models import Jugador, Turno, Partida, PartidaJugador, Falta, Torneo, TorneoJugador, TorneoEnfrentamiento, RetoResultado
from app.database import get_session
from app.servicios.aura import AuraJugador, ranking_aura
from app.servicios.fechas import FechaUTC
from app.servicios.juego import cargar_partidas
from app.servicios.jugadores import JugadorStats, calcular_stats, listar_jugadores as consultar_jugadores

router = APIRouter(prefix="/api/jugadores", tags=["jugadores"])


class JugadorCreate(BaseModel):
    nombre: str


class H2HRecord(BaseModel):
    jugador_id: int
    nombre: str
    ganadas: int
    jugadas: int


class PartidaResumenJugador(BaseModel):
    id: int
    fecha: datetime
    modalidad: str
    gano: bool
    rival_nombres: list[str]


@router.get("", response_model=list[Jugador])
def listar_jugadores(session: Session = Depends(get_session)):
    # Devuelve siempre todos (activos e inactivos) — la pantalla de gestión los necesita todos
    return consultar_jugadores(session)


@router.post("", response_model=Jugador, status_code=201)
def crear_jugador(datos: JugadorCreate, session: Session = Depends(get_session)):
    existente = session.exec(select(Jugador).where(Jugador.nombre == datos.nombre)).first()
    if existente:
        raise HTTPException(status_code=409, detail="Ya existe un jugador con ese nombre")
    jugador = Jugador(nombre=datos.nombre)
    session.add(jugador)
    session.commit()
    session.refresh(jugador)
    return jugador


@router.put("/{jugador_id}", response_model=Jugador)
def editar_jugador(jugador_id: int, datos: JugadorCreate, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    existente = session.exec(select(Jugador).where(Jugador.nombre == datos.nombre)).first()
    if existente and existente.id != jugador_id:
        raise HTTPException(status_code=409, detail="Ya existe un jugador con ese nombre")
    jugador.nombre = datos.nombre
    session.add(jugador)
    session.commit()
    session.refresh(jugador)
    return jugador


@router.get("/stats", response_model=list[JugadorStats])
def stats_todos(
    incluir_inactivos: bool = False,
    modalidad: Optional[str] = None,
    desde: Optional[FechaUTC] = None,
    hasta: Optional[FechaUTC] = None,
    session: Session = Depends(get_session),
):
    jugadores = consultar_jugadores(session, incluir_inactivos)
    return [calcular_stats(session, j, modalidad, desde, hasta) for j in jugadores]


class JuegoCamara(BaseModel):
    tiros: int
    mete: float             # fracción de tiros en los que metió (bola legal; en bola 9, cualquiera sin falta)
    esperado: float         # la que saca el grupo de media desde esas mismas posiciones
    margen: float           # si `mete` − `esperado` no lo supera, puede ser suerte
    tramos: list[list[int]]           # [metidos, tirados] en fáciles, medios y difíciles
    deja: Optional[float] = None      # probabilidad de meter que le deja al rival
    dejados: int = 0


class JuegoBandas(BaseModel):
    blanca: int             # tiros en que la blanca dio en banda antes de tocar bola
    blanca_mete: int        # de esos, los que metieron
    bola: int               # metidas que dieron en banda antes de entrar
    seguidas: int           # metidas que la cámara siguió hasta la tronera


class JuegoJugador(BaseModel):
    jugador_id: int
    visitas: int
    ataque: float                     # bolas propias por visita a la mesa
    encaja: Optional[float] = None    # bolas que saca el rival en la visita siguiente
    balance: Optional[float] = None   # ataque − encaja
    margen: Optional[float] = None    # un balance menor que esto puede ser suerte
    camara: Optional[JuegoCamara] = None
    bandas: Optional[JuegoBandas] = None


class JuegoRecord(BaseModel):
    jugador_id: int
    partida_id: int
    tiro_id: int
    turno: int
    prob: float


class JuegoResponse(BaseModel):
    jugadores: list[JuegoJugador]
    tiro_dificil: Optional[JuegoRecord] = None    # el más difícil que se ha metido
    mejor_defensa: Optional[JuegoRecord] = None   # el que peor posición dejó, sin falta


def _en_filtro(p: Partida, modalidad: Optional[str], desde: Optional[datetime], hasta: Optional[datetime]) -> bool:
    return ((not modalidad or p.modalidad == modalidad)
            and (not desde or p.fecha >= desde) and (not hasta or p.fecha <= hasta))


@router.get("/juego", response_model=JuegoResponse)
def ataque_y_defensa(
    modalidad: Optional[str] = None,
    desde: Optional[FechaUTC] = None,
    hasta: Optional[FechaUTC] = None,
    session: Session = Depends(get_session),
):
    """Ataque, defensa y puntería. Solo partidas terminadas: a medias falta saber qué hizo el rival."""
    partidas = session.exec(select(Partida).where(Partida.estado == "finalizada")).all()
    contar = {p.id for p in partidas if _en_filtro(p, modalidad, desde, hasta)}
    faltas = {f.id: f.nombre for f in session.exec(select(Falta)).all()}
    return calcular(cargar_partidas(session, partidas), contar, faltas)


@router.get("/aura", response_model=list[AuraJugador])
def aura(
    modalidad: Optional[str] = None,
    desde: Optional[FechaUTC] = None,
    hasta: Optional[FechaUTC] = None,
    session: Session = Depends(get_session),
):
    """Ranking de aura, de más a menos. Solo partidas terminadas y grabadas por la cámara."""
    partidas = session.exec(select(Partida).where(Partida.estado == "finalizada")).all()
    return ranking_aura(session, [p for p in partidas if _en_filtro(p, modalidad, desde, hasta)])


@router.get("/{jugador_id}/stats", response_model=JugadorStats)
def stats_jugador(jugador_id: int, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    return calcular_stats(session, jugador)


@router.get("/{jugador_id}/h2h", response_model=list[H2HRecord])
def head_to_head(jugador_id: int, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")

    participaciones = session.exec(
        select(PartidaJugador).where(PartidaJugador.jugador_id == jugador_id)
    ).all()

    h2h: dict[int, dict] = {}
    for pj in participaciones:
        partida = session.get(Partida, pj.partida_id)
        if not partida or not partida.ganador_equipo:
            continue
        gano = pj.equipo == partida.ganador_equipo
        rival_equipo = 2 if pj.equipo == 1 else 1
        rivales = session.exec(
            select(PartidaJugador).where(
                PartidaJugador.partida_id == pj.partida_id,
                PartidaJugador.equipo == rival_equipo,
            )
        ).all()
        for rival in rivales:
            if rival.jugador_id not in h2h:
                h2h[rival.jugador_id] = {"jugador_id": rival.jugador_id, "ganadas": 0, "jugadas": 0}
            h2h[rival.jugador_id]["jugadas"] += 1
            if gano:
                h2h[rival.jugador_id]["ganadas"] += 1

    result = []
    for opp_id, stats in h2h.items():
        opp = session.get(Jugador, opp_id)
        if opp:
            result.append(H2HRecord(
                jugador_id=opp_id,
                nombre=opp.nombre,
                ganadas=stats["ganadas"],
                jugadas=stats["jugadas"],
            ))
    return sorted(result, key=lambda x: (-x.jugadas, x.nombre))


class ColorUpdate(BaseModel):
    color: Optional[str] = None  # hex string o null para quitar


@router.patch("/{jugador_id}/color", response_model=Jugador)
def actualizar_color(jugador_id: int, datos: ColorUpdate, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    jugador.color = datos.color
    session.add(jugador)
    session.commit()
    session.refresh(jugador)
    return jugador


@router.get("/{jugador_id}/ultimas-partidas", response_model=list[PartidaResumenJugador])
def ultimas_partidas(jugador_id: int, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")

    participaciones = session.exec(
        select(PartidaJugador).where(PartidaJugador.jugador_id == jugador_id)
    ).all()

    result = []
    for pj in participaciones:
        partida = session.get(Partida, pj.partida_id)
        if not partida or not partida.ganador_equipo:
            continue
        gano = pj.equipo == partida.ganador_equipo
        rival_equipo = 2 if pj.equipo == 1 else 1
        rivales = session.exec(
            select(PartidaJugador).where(
                PartidaJugador.partida_id == pj.partida_id,
                PartidaJugador.equipo == rival_equipo,
            )
        ).all()
        rival_nombres = []
        for r in rivales:
            opp = session.get(Jugador, r.jugador_id)
            if opp:
                rival_nombres.append(opp.nombre)
        result.append(PartidaResumenJugador(
            id=partida.id,
            fecha=partida.fecha,
            modalidad=partida.modalidad,
            gano=gano,
            rival_nombres=rival_nombres,
        ))

    result.sort(key=lambda x: x.fecha, reverse=True)
    return result[:5]


@router.patch("/{jugador_id}/activo", response_model=Jugador)
def toggle_activo(jugador_id: int, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    jugador.activo = not jugador.activo
    session.add(jugador)
    session.commit()
    session.refresh(jugador)
    return jugador


class EnWrapped(BaseModel):
    en_wrapped: bool


@router.patch("/{jugador_id}/wrapped", response_model=Jugador)
def elegir_wrapped(jugador_id: int, datos: EnWrapped, session: Session = Depends(get_session)):
    """Si sale en el Wrapped. Es de todos, no de cada móvil: el resumen debe ser el mismo para el grupo."""
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    jugador.en_wrapped = datos.en_wrapped
    session.add(jugador)
    session.commit()
    session.refresh(jugador)
    return jugador


class TorneoHistorialItem(BaseModel):
    id: int
    nombre: str
    modalidad: str
    fecha: datetime
    fecha_fin: Optional[datetime]
    estado: str
    posicion: int
    victorias: int
    derrotas: int
    puntos: int
    total_jugadores: int


@router.get("/{jugador_id}/torneos", response_model=list[TorneoHistorialItem])
def torneos_jugador(jugador_id: int, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")

    participaciones = session.exec(
        select(TorneoJugador).where(TorneoJugador.jugador_id == jugador_id)
    ).all()

    result = []
    for tj in participaciones:
        torneo = session.get(Torneo, tj.torneo_id)
        if not torneo:
            continue

        tjs = session.exec(select(TorneoJugador).where(TorneoJugador.torneo_id == torneo.id)).all()
        jugador_ids = [t.jugador_id for t in tjs]
        enfrentamientos = session.exec(
            select(TorneoEnfrentamiento).where(TorneoEnfrentamiento.torneo_id == torneo.id)
        ).all()

        stats = {jid: {"victorias": 0, "derrotas": 0} for jid in jugador_ids}
        for enf in enfrentamientos:
            if enf.partida_id is None:
                continue
            partida = session.get(Partida, enf.partida_id)
            if not partida or partida.estado != "finalizada" or not partida.ganador_equipo:
                continue
            pjs = session.exec(select(PartidaJugador).where(PartidaJugador.partida_id == partida.id)).all()
            eq1_ids = [pj.jugador_id for pj in pjs if pj.equipo == 1]
            eq2_ids = [pj.jugador_id for pj in pjs if pj.equipo == 2]
            ganador = eq1_ids[0] if (partida.ganador_equipo == 1 and eq1_ids) else (eq2_ids[0] if eq2_ids else None)
            perdedor = eq2_ids[0] if (partida.ganador_equipo == 1 and eq2_ids) else (eq1_ids[0] if eq1_ids else None)
            if ganador and ganador in stats:
                stats[ganador]["victorias"] += 1
            if perdedor and perdedor in stats:
                stats[perdedor]["derrotas"] += 1

        clasificacion = sorted(
            jugador_ids,
            key=lambda jid: (-stats[jid]["victorias"] * 3, stats[jid]["derrotas"]),
        )
        try:
            posicion = clasificacion.index(jugador_id) + 1
        except ValueError:
            posicion = len(jugador_ids)

        s = stats.get(jugador_id, {"victorias": 0, "derrotas": 0})
        result.append(TorneoHistorialItem(
            id=torneo.id,
            nombre=torneo.nombre,
            modalidad=torneo.modalidad,
            fecha=torneo.fecha,
            fecha_fin=torneo.fecha_fin,
            estado=torneo.estado,
            posicion=posicion,
            victorias=s["victorias"],
            derrotas=s["derrotas"],
            puntos=s["victorias"] * 3,
            total_jugadores=len(jugador_ids),
        ))

    result.sort(key=lambda x: x.fecha, reverse=True)
    return result


@router.delete("/{jugador_id}", status_code=204)
def eliminar_jugador(jugador_id: int, session: Session = Depends(get_session)):
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    # Sus turnos y su equipo son parte de partidas de otros: quitarlos las rompería
    for tabla in (PartidaJugador, TorneoJugador, Turno):
        if session.exec(select(tabla).where(tabla.jugador_id == jugador_id)).first():
            raise HTTPException(status_code=409, detail="Ya ha jugado: desactívalo para ocultarlo sin perder sus partidas")
    for resultado in session.exec(select(RetoResultado).where(RetoResultado.jugador_id == jugador_id)).all():
        session.delete(resultado)    # lo que practicó es solo suyo
    session.delete(jugador)
    session.commit()
