from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from pydantic import BaseModel
from typing import Optional

from app.models import Partida, PartidaJugador, Turno, Jugador, Bola, Falta
from app.database import get_session
from app.logic import evaluar_turno
from app.logic_logros import LogroNuevo, snapshot_logros, calcular_logros_nuevos
from app import events


def _jugadores_de_partida(session: Session, partida_id: int) -> dict[int, str]:
    """{jugador_id: nombre} de todos los participantes de la partida."""
    pjs = session.exec(
        select(PartidaJugador).where(PartidaJugador.partida_id == partida_id)
    ).all()
    ids = [pj.jugador_id for pj in pjs]
    if not ids:
        return {}
    jugadores = session.exec(select(Jugador).where(Jugador.id.in_(ids))).all()
    return {j.id: j.nombre for j in jugadores}

router = APIRouter(prefix="/api/partidas", tags=["turnos"])


def _aplicar_auto_scratch(session: Session, partida: Partida, bolas: list[int], falta_id: Optional[int]) -> Optional[int]:
    """Devuelve la falta efectiva auto-detectando 'Blanca dentro (Scratch)' al meter la 0.

    Se omite cuando la 8 entra en Bola 8 (lo maneja la lógica de partida) o cuando
    la 9 entra en Bola 9 (respot — lo maneja _evaluar_bola9).
    """
    es_bola9 = partida.modalidad == "bola9"
    omitir = (
        (not es_bola9 and 8 in bolas) or
        (es_bola9 and 9 in bolas)
    )
    if 0 in bolas and not omitir:
        falta_blanca = session.exec(
            select(Falta).where(Falta.nombre == "Blanca dentro (Scratch)")
        ).first()
        if falta_blanca:
            return falta_blanca.id
    return falta_id


# Las deduce logic.py en cada evaluación: no son algo que haya pasado en el turno, así que
# no se arrastran al recalcular (corregir un turno anterior puede dejarlas sin sentido).
FALTAS_DEDUCIDAS = ("Bola 8 ilegal", "Tres faltas consecutivas")


def _mas_grave(session: Session, faltas_ids: list[int]) -> Optional[int]:
    """La falta que cuenta para la partida: la primera que la pierde o, si no hay, la primera."""
    pierden = set(session.exec(select(Falta.id).where(Falta.penalizacion == "pierde_partida")).all())
    return next((f for f in faltas_ids if f in pierden), faltas_ids[0] if faltas_ids else None)


def _poner_faltas(session: Session, partida: Partida, turno: Turno, faltas_ids: list[int]) -> None:
    """Guarda todas las faltas del turno (con la blanca dentro autodetectada) y la que cuenta."""
    scratch = _aplicar_auto_scratch(session, partida, turno.bolas_metidas, None)
    turno.faltas_ids = list(dict.fromkeys(([scratch] if scratch else []) + faltas_ids))
    turno.falta_id = _mas_grave(session, turno.faltas_ids)


def _quitar_deducidas(session: Session, turno: Turno, deducidas: dict[str, int]) -> None:
    """Deja en el turno solo las faltas que se apuntaron, para volver a evaluarlo."""
    apuntadas = [f for f in turno.faltas_ids if f not in deducidas.values()]
    if apuntadas:
        turno.falta_id = _mas_grave(session, apuntadas)
    elif turno.falta_id == deducidas.get("Bola 8 ilegal"):
        turno.falta_id = None
    # Turnos antiguos sin lista de faltas: con «Tres faltas consecutivas» no se sabe cuál
    # fue la tercera, se queda como está.


def _reset_y_replay(session: Session, partida: Partida) -> dict:
    """Resetea la partida al estado inicial y re-evalúa todos sus turnos en orden.

    - Preserva la `fecha_fin` original (no la pisa con `now()` al re-finalizar).
    - Detiene el replay en el primer turno que finalice la partida, para que los
      turnos posteriores no sobrescriban ganador/siguiente jugador.
    Devuelve el resultado del último turno evaluado.
    """
    fecha_fin_original = partida.fecha_fin

    primer_jugador = session.exec(
        select(PartidaJugador)
        .where(PartidaJugador.partida_id == partida.id)
        .order_by(PartidaJugador.orden)
    ).first()

    partida.estado = "en_curso"
    partida.ganador_equipo = None
    partida.fecha_fin = None
    partida.equipo1_grupo = None
    partida.equipo2_grupo = None
    partida.siguiente_jugador_id = primer_jugador.jugador_id if primer_jugador else None
    partida.bola_en_mano = False

    todos_turnos = session.exec(
        select(Turno).where(Turno.partida_id == partida.id).order_by(Turno.numero)
    ).all()

    deducidas = {f.nombre: f.id for f in session.exec(
        select(Falta).where(Falta.nombre.in_(FALTAS_DEDUCIDAS))).all()}

    ultimo_resultado: dict = {}
    for t in todos_turnos:
        _quitar_deducidas(session, t, deducidas)
        ultimo_resultado = evaluar_turno(session, partida, t)
        if partida.estado == "finalizada":
            break

    # Preservar la hora de fin original (evita corromper duración al editar).
    if partida.estado == "finalizada" and fecha_fin_original is not None:
        partida.fecha_fin = fecha_fin_original

    return ultimo_resultado


class TurnoCreate(BaseModel):
    jugador_id: int
    bolas_metidas: list[int] = []  # números de bola (0-15)
    falta_id: Optional[int] = None
    falta_ids: list[int] = []      # todas las faltas del turno (para stats)
    bola_en_mano: bool = False


def _todas(datos) -> list[int]:
    """Faltas que envía el cliente: la lista completa o, si no la manda, solo falta_id."""
    return ([datos.falta_id] if datos.falta_id else []) + datos.falta_ids


class TurnoResponse(BaseModel):
    id: int
    partida_id: int
    jugador_id: int
    falta_id: Optional[int]
    numero: int
    repite: bool
    bola_en_mano: bool
    es_respot: bool = False
    bolas_metidas: list[int]
    faltas_ids: list[int] = []     # todas las del turno; falta_id es la que cuenta
    # Resultado de la evaluación
    grupos_asignados: bool = False
    partida_finalizada: bool = False
    ganador_equipo: Optional[int] = None
    siguiente_jugador_id: Optional[int] = None
    bola_en_mano_siguiente: bool = False
    logros_nuevos: list[LogroNuevo] = []


def _respuesta(t: Turno, **resultado) -> TurnoResponse:
    return TurnoResponse(
        id=t.id,
        partida_id=t.partida_id,
        jugador_id=t.jugador_id,
        falta_id=t.falta_id,
        numero=t.numero,
        repite=t.repite,
        bola_en_mano=t.bola_en_mano,
        es_respot=t.es_respot,
        bolas_metidas=t.bolas_metidas,
        faltas_ids=t.faltas_ids,
        **resultado,
    )


@router.get("/{partida_id}/turnos", response_model=list[TurnoResponse])
def listar_turnos(partida_id: int, session: Session = Depends(get_session)):
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    turnos = session.exec(
        select(Turno).where(Turno.partida_id == partida_id).order_by(Turno.numero)
    ).all()
    return [_respuesta(t) for t in turnos]


@router.post("/{partida_id}/turnos", response_model=TurnoResponse, status_code=201)
def registrar_turno(
    partida_id: int,
    datos: TurnoCreate,
    session: Session = Depends(get_session),
):
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    if partida.estado != "en_curso":
        raise HTTPException(status_code=400, detail="La partida ya ha finalizado")
    if not session.get(Jugador, datos.jugador_id):
        raise HTTPException(status_code=404, detail="Jugador no encontrado")

    # Validar bolas
    for b in datos.bolas_metidas:
        bola = session.get(Bola, b)
        if not bola:
            raise HTTPException(status_code=400, detail=f"Bola {b} no existe")

    # Número de turno
    ultimo = session.exec(
        select(Turno)
        .where(Turno.partida_id == partida_id)
        .order_by(Turno.numero.desc())
    ).first()
    numero = (ultimo.numero + 1) if ultimo else 1

    # Guardia de concurrencia: si ya existe ese número de turno, hay race condition
    if session.exec(select(Turno).where(
        Turno.partida_id == partida_id, Turno.numero == numero
    )).first():
        raise HTTPException(
            status_code=409,
            detail="Conflicto: otro turno fue registrado simultáneamente. Recarga la partida.",
        )

    # Snapshot de logros ANTES de mutar (para detectar los recién desbloqueados)
    nombres_map = _jugadores_de_partida(session, partida_id)
    antes_map = snapshot_logros(list(nombres_map.keys()), session)

    turno = Turno(
        partida_id=partida_id,
        jugador_id=datos.jugador_id,
        numero=numero,
        bola_en_mano=datos.bola_en_mano,
        repite=False,
    )
    turno.bolas_metidas = datos.bolas_metidas
    _poner_faltas(session, partida, turno, _todas(datos))

    session.add(turno)
    session.flush()

    resultado = evaluar_turno(session, partida, turno)

    session.add(partida)
    session.commit()
    session.refresh(turno)
    events.broadcast(partida_id)

    logros_nuevos = calcular_logros_nuevos(antes_map, nombres_map, session)

    return _respuesta(
        turno,
        grupos_asignados=resultado["grupos_asignados"],
        partida_finalizada=resultado["partida_finalizada"],
        ganador_equipo=resultado["ganador_equipo"],
        siguiente_jugador_id=resultado["siguiente_jugador_id"],
        bola_en_mano_siguiente=resultado["bola_en_mano_siguiente"],
        logros_nuevos=logros_nuevos,
    )


class TurnoInsertar(BaseModel):
    despues_de_numero: int   # 0 = antes del primer turno
    jugador_id: int
    bolas_metidas: list[int] = []
    falta_id: Optional[int] = None
    falta_ids: list[int] = []
    bola_en_mano: bool = False


@router.post("/{partida_id}/turnos/insertar", response_model=list[TurnoResponse])
def insertar_turno(
    partida_id: int,
    datos: TurnoInsertar,
    session: Session = Depends(get_session),
):
    """Inserta un turno entre dos existentes, renumera los posteriores y hace replay."""
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    if not session.get(Jugador, datos.jugador_id):
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    for b in datos.bolas_metidas:
        if not session.get(Bola, b):
            raise HTTPException(status_code=400, detail=f"Bola {b} no existe")

    # Renumerar todos los turnos con numero > despues_de_numero
    turnos_posteriores = session.exec(
        select(Turno)
        .where(Turno.partida_id == partida_id, Turno.numero > datos.despues_de_numero)
        .order_by(Turno.numero.desc())   # desc para evitar colisiones de unique constraint
    ).all()
    for t in turnos_posteriores:
        t.numero += 1
        session.add(t)
    session.flush()

    nuevo = Turno(
        partida_id=partida_id,
        jugador_id=datos.jugador_id,
        numero=datos.despues_de_numero + 1,
        bola_en_mano=datos.bola_en_mano,
        repite=False,
    )
    nuevo.bolas_metidas = datos.bolas_metidas
    _poner_faltas(session, partida, nuevo, _todas(datos))
    session.add(nuevo)
    session.flush()

    # Resetear partida y hacer replay completo
    _reset_y_replay(session, partida)

    session.add(partida)
    session.commit()
    events.broadcast(partida_id)

    # Devolver todos los turnos actualizados
    turnos_final = session.exec(
        select(Turno).where(Turno.partida_id == partida_id).order_by(Turno.numero)
    ).all()
    return [_respuesta(t) for t in turnos_final]


class TurnoEdit(BaseModel):
    bolas_metidas: list[int]
    falta_id: Optional[int] = None
    falta_ids: list[int] = []
    jugador_id: Optional[int] = None


@router.post("/{partida_id}/turnos/{turno_id}/editar", response_model=TurnoResponse)
def editar_turno(
    partida_id: int,
    turno_id: int,
    datos: TurnoEdit,
    session: Session = Depends(get_session),
):
    """Edita bolas y falta de un turno ya registrado y recalcula el estado completo por replay."""
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")

    turno = session.get(Turno, turno_id)
    if not turno or turno.partida_id != partida_id:
        raise HTTPException(status_code=404, detail="Turno no encontrado")

    # Validar bolas
    for b in datos.bolas_metidas:
        if not session.get(Bola, b):
            raise HTTPException(status_code=400, detail=f"Bola {b} no existe")

    # Aplicar los cambios al turno
    if datos.jugador_id is not None:
        turno.jugador_id = datos.jugador_id
    turno.bolas_metidas = datos.bolas_metidas
    _poner_faltas(session, partida, turno, _todas(datos))

    # Resetear partida al estado inicial y hacer replay completo
    ultimo_resultado = _reset_y_replay(session, partida)

    session.add(partida)
    session.commit()
    session.refresh(turno)
    events.broadcast(partida_id)

    partida2 = session.get(Partida, partida_id)
    turno_resultado = {
        "grupos_asignados":       ultimo_resultado.get("grupos_asignados", False),
        "partida_finalizada":     partida2.estado == "finalizada",
        "ganador_equipo":         partida2.ganador_equipo,
        "siguiente_jugador_id":   partida2.siguiente_jugador_id,
        "bola_en_mano_siguiente": partida2.bola_en_mano,
    }

    return _respuesta(turno, **turno_resultado)


@router.post("/{partida_id}/turnos/{turno_id}/eliminar", status_code=204)
def eliminar_turno(
    partida_id: int,
    turno_id: int,
    session: Session = Depends(get_session),
):
    """Elimina un turno concreto, renumera los posteriores y recalcula por replay."""
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")

    turno = session.get(Turno, turno_id)
    if not turno or turno.partida_id != partida_id:
        raise HTTPException(status_code=404, detail="Turno no encontrado")

    numero_eliminado = turno.numero
    session.delete(turno)
    session.flush()

    # Renumerar turnos posteriores (asc para evitar colisiones de unique constraint)
    posteriores = session.exec(
        select(Turno)
        .where(Turno.partida_id == partida_id, Turno.numero > numero_eliminado)
        .order_by(Turno.numero.asc())
    ).all()
    for t in posteriores:
        t.numero -= 1
        session.add(t)
    session.flush()

    # Resetear y replay
    _reset_y_replay(session, partida)

    session.add(partida)
    session.commit()
    events.broadcast(partida_id)


@router.delete("/{partida_id}/turnos/ultimo", status_code=204)
def deshacer_ultimo_turno(partida_id: int, session: Session = Depends(get_session)):
    """Elimina el último turno y recalcula el estado completo de la partida por replay."""
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")

    turnos = session.exec(
        select(Turno).where(Turno.partida_id == partida_id).order_by(Turno.numero)
    ).all()

    if not turnos:
        raise HTTPException(status_code=400, detail="No hay turnos que deshacer")

    # Borrar el último
    session.delete(turnos[-1])
    session.flush()

    # Resetear partida al estado inicial y hacer replay de los turnos restantes
    _reset_y_replay(session, partida)

    session.add(partida)
    session.commit()
    events.broadcast(partida_id)
