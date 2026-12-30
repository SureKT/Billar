import json
from dataclasses import dataclass, field

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select
from pydantic import BaseModel
from typing import Optional

from app.models import Partida, PartidaJugador, Turno, Jugador, Falta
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


def _renumerar(session: Session, partida_id: int, desde: int, paso: int) -> None:
    """Desplaza los turnos con numero >= desde. En dos pasadas, por negativos: SQLite comprueba
    que el número no se repita fila a fila y a medio desplazar habría dos iguales."""
    session.flush()
    de_la_partida = Turno.partida_id == partida_id
    session.exec(update(Turno).where(de_la_partida, Turno.numero >= desde).values(numero=-(Turno.numero + paso)))
    session.exec(update(Turno).where(de_la_partida, Turno.numero < 0).values(numero=-Turno.numero))
    session.expire_all()


@dataclass
class Repaso:
    """Resultado de volver a evaluar la partida."""
    ultimo: dict = field(default_factory=dict)              # evaluación del último turno
    no_tocaba: dict[int, int] = field(default_factory=dict)  # turno → jugador al que le tocaba


def _reset_y_replay(
    session: Session, partida: Partida,
    saca: Optional[int] = None, reasignar: Optional[tuple[int, int]] = None,
) -> Repaso:
    """Resetea la partida al estado inicial y re-evalúa todos sus turnos en orden.

    - Preserva la `fecha_fin` original (no la pisa con `now()` al re-finalizar).
    - El primer turno que finaliza la partida la cierra: los posteriores quedan anulados
      (no se evalúan ni cuentan en las estadísticas).
    - `saca`: quién abre la partida. Por defecto, el jugador del primer turno.
    - `reasignar` = (número, jugador): ese turno pasa a ser suyo, y los siguientes, de
      quien toque. Sin él los jugadores no se tocan, solo se dice cuáles no cuadran.
    """
    fecha_fin_original = partida.fecha_fin

    todos_turnos = session.exec(
        select(Turno).where(Turno.partida_id == partida.id).order_by(Turno.numero)
    ).all()
    if saca is None and todos_turnos:
        saca = todos_turnos[0].jugador_id
    if saca is None:
        saca = session.exec(
            select(PartidaJugador.jugador_id)
            .where(PartidaJugador.partida_id == partida.id)
            .order_by(PartidaJugador.orden)
        ).first()

    partida.estado = "en_curso"
    partida.ganador_equipo = None
    partida.fecha_fin = None
    partida.equipo1_grupo = None
    partida.equipo2_grupo = None
    partida.siguiente_jugador_id = saca
    partida.bola_en_mano = False

    deducidas = {f.nombre: f.id for f in session.exec(
        select(Falta).where(Falta.nombre.in_(FALTAS_DEDUCIDAS))).all()}

    repaso = Repaso()
    for t in todos_turnos:
        t.anulado = partida.estado == "finalizada"
        if t.anulado:
            continue
        if reasignar and t.numero == reasignar[0]:
            t.jugador_id = reasignar[1]
        elif reasignar and t.numero > reasignar[0]:
            t.jugador_id = partida.siguiente_jugador_id
        elif t.jugador_id != partida.siguiente_jugador_id:
            repaso.no_tocaba[t.id] = partida.siguiente_jugador_id
        t.bola_en_mano = partida.bola_en_mano   # la da la falta del turno anterior
        _quitar_deducidas(session, t, deducidas)
        repaso.ultimo = evaluar_turno(session, partida, t)

    # Preservar la hora de fin original (evita corromper duración al editar).
    if partida.estado == "finalizada" and fecha_fin_original is not None:
        partida.fecha_fin = fecha_fin_original

    return repaso


def _antes_de_corregir(session: Session, partida: Partida) -> Repaso:
    """Qué turnos no cuadraban ya, para no achacárselos a la corrección que viene."""
    fecha_fin = partida.fecha_fin
    repaso = _reset_y_replay(session, partida)
    partida.fecha_fin = fecha_fin   # el replay de después la necesita aunque este no acabe
    return repaso


class CambioJugador(BaseModel):
    turno_id: int
    numero: int
    jugador_id: int   # a quién pasaría el turno


class Reasignacion(BaseModel):
    """Turnos posteriores a una corrección que ya no son de quien los tiene apuntados."""
    cambios: list[CambioJugador]
    ganador_equipo: Optional[int]   # si se aceptan; null = la partida queda en curso


def _proponer_reasignacion(
    session: Session, partida: Partida, antes: Repaso, ahora: Repaso, corregido: Optional[int] = None,
) -> Optional[Reasignacion]:
    """Lo que cambiaría al reasignar los jugadores, sin aplicarlo. Llamar tras el commit.

    Solo mira los descuadres que ha provocado la corrección: los que ya estaban son
    decisión de la persona, igual que el jugador del turno corregido.
    """
    nuevos = [tid for tid in ahora.no_tocaba if tid not in antes.no_tocaba and tid != corregido]
    if not nuevos:
        return None
    jugador_id = ahora.no_tocaba[nuevos[0]]
    turnos = session.exec(select(Turno).where(Turno.partida_id == partida.id).order_by(Turno.numero)).all()
    tenia = {t.id: t.jugador_id for t in turnos}
    desde = next(t.numero for t in turnos if t.id == nuevos[0])
    _reset_y_replay(session, partida, reasignar=(desde, jugador_id))
    propuesta = Reasignacion(
        cambios=[CambioJugador(turno_id=t.id, numero=t.numero, jugador_id=t.jugador_id)
                 for t in turnos if t.jugador_id != tenia[t.id]],
        ganador_equipo=partida.ganador_equipo,
    )
    session.rollback()   # era una simulación
    return propuesta


def _validar(session: Session, partida: Partida, jugador_id: int, bolas: list[int]) -> None:
    """Lo que no puede pasar en ningún turno, se registre, se inserte o se corrija."""
    if not session.get(Jugador, jugador_id):
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    if jugador_id not in _jugadores_de_partida(session, partida.id):
        raise HTTPException(status_code=400, detail="Ese jugador no está en la partida")
    if len(bolas) != len(set(bolas)):
        raise HTTPException(status_code=400, detail="Hay una bola repetida")
    ultima = 9 if partida.modalidad == "bola9" else 15
    for b in bolas:
        if not 0 <= b <= ultima:
            raise HTTPException(status_code=400, detail=f"La bola {b} no se usa en esta partida")


class TurnoCreate(BaseModel):
    jugador_id: int
    bolas_metidas: list[int] = []  # números de bola (0-15)
    falta_id: Optional[int] = None
    falta_ids: list[int] = []      # todas las faltas del turno (para stats)
    bola_en_mano: bool = False
    camara: bool = False           # lo apunta la cámara: avisar a los móviles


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
    anulado: bool = False          # quedó detrás del final de la partida: no cuenta
    bolas_metidas: list[int]
    faltas_ids: list[int] = []     # todas las del turno; falta_id es la que cuenta
    # Resultado de la evaluación
    grupos_asignados: bool = False
    partida_finalizada: bool = False
    ganador_equipo: Optional[int] = None
    siguiente_jugador_id: Optional[int] = None
    bola_en_mano_siguiente: bool = False
    logros_nuevos: list[LogroNuevo] = []
    reasignar: Optional[Reasignacion] = None   # al editar: turnos que ahora serían de otro


class Correccion(BaseModel):
    """La partida después de insertar, eliminar o reasignar turnos."""
    turnos: list[TurnoResponse]
    reasignar: Optional[Reasignacion] = None


def _correccion(session: Session, partida_id: int, reasignar: Optional[Reasignacion] = None) -> Correccion:
    turnos = session.exec(select(Turno).where(Turno.partida_id == partida_id).order_by(Turno.numero)).all()
    return Correccion(turnos=[_respuesta(t) for t in turnos], reasignar=reasignar)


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
        anulado=t.anulado,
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
    _validar(session, partida, datos.jugador_id, datos.bolas_metidas)
    if partida.siguiente_jugador_id is not None and datos.jugador_id != partida.siguiente_jugador_id:
        # Casi siempre, el mismo tiro apuntado desde otro móvil o por la cámara
        raise HTTPException(status_code=409, detail="No le toca a ese jugador: puede que el turno ya esté apuntado")
    # A la cámara no se le exige: si antes confundió una bola, perder el turno sería peor
    if not datos.camara:
        ya = {b for t in partida.turnos for b in t.bolas_metidas if b != 0}
        if repetidas := sorted(ya & set(datos.bolas_metidas)):
            raise HTTPException(status_code=409, detail=f"La bola {repetidas[0]} ya estaba metida")

    # Número de turno
    ultimo = session.exec(
        select(Turno)
        .where(Turno.partida_id == partida_id)
        .order_by(Turno.numero.desc())
    ).first()
    numero = (ultimo.numero + 1) if ultimo else 1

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
    try:
        session.flush()
    except IntegrityError:   # otro turno con el mismo número ha llegado a la vez
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Conflicto: otro turno fue registrado simultáneamente. Recarga la partida.",
        )

    resultado = evaluar_turno(session, partida, turno)

    session.add(partida)
    session.commit()
    session.refresh(turno)
    events.broadcast(partida_id)

    logros_nuevos = calcular_logros_nuevos(antes_map, nombres_map, session)

    respuesta = _respuesta(
        turno,
        grupos_asignados=resultado["grupos_asignados"],
        partida_finalizada=resultado["partida_finalizada"],
        ganador_equipo=resultado["ganador_equipo"],
        siguiente_jugador_id=resultado["siguiente_jugador_id"],
        bola_en_mano_siguiente=resultado["bola_en_mano_siguiente"],
        logros_nuevos=logros_nuevos,
    )
    if datos.camara:   # nadie ha tocado el móvil: que se enteren todos, logros incluidos
        events.enviar(partida_id, json.dumps({"turno": respuesta.model_dump()}))
    return respuesta


class TurnoInsertar(BaseModel):
    despues_de_numero: int   # 0 = antes del primer turno
    jugador_id: int
    bolas_metidas: list[int] = []
    falta_id: Optional[int] = None
    falta_ids: list[int] = []
    bola_en_mano: bool = False


@router.post("/{partida_id}/turnos/insertar", response_model=Correccion)
def insertar_turno(
    partida_id: int,
    datos: TurnoInsertar,
    session: Session = Depends(get_session),
):
    """Inserta un turno entre dos existentes, renumera los posteriores y hace replay."""
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    _validar(session, partida, datos.jugador_id, datos.bolas_metidas)

    antes = _antes_de_corregir(session, partida)

    _renumerar(session, partida_id, datos.despues_de_numero + 1, +1)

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
    ahora = _reset_y_replay(session, partida)

    session.add(partida)
    session.commit()
    events.broadcast(partida_id)
    return _correccion(session, partida_id, _proponer_reasignacion(session, partida, antes, ahora, nuevo.id))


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

    _validar(session, partida, datos.jugador_id or turno.jugador_id, datos.bolas_metidas)

    antes = _antes_de_corregir(session, partida)

    # Aplicar los cambios al turno
    if datos.jugador_id is not None:
        turno.jugador_id = datos.jugador_id
    turno.bolas_metidas = datos.bolas_metidas
    turno.es_respot = False     # lo vuelve a decidir el replay
    _poner_faltas(session, partida, turno, _todas(datos))

    # Resetear partida al estado inicial y hacer replay completo
    ahora = _reset_y_replay(session, partida)

    session.add(partida)
    session.commit()
    events.broadcast(partida_id)

    respuesta = _respuesta(
        turno,
        grupos_asignados=ahora.ultimo.get("grupos_asignados", False),
        partida_finalizada=partida.estado == "finalizada",
        ganador_equipo=partida.ganador_equipo,
        siguiente_jugador_id=partida.siguiente_jugador_id,
        bola_en_mano_siguiente=partida.bola_en_mano,
    )
    respuesta.reasignar = _proponer_reasignacion(session, partida, antes, ahora, turno.id)
    return respuesta


class Reasignar(BaseModel):
    desde_turno_id: int
    jugador_id: int   # de quién es ese turno; los siguientes, de quien toque


@router.post("/{partida_id}/turnos/reasignar", response_model=Correccion)
def reasignar_turnos(partida_id: int, datos: Reasignar, session: Session = Depends(get_session)):
    """Cambia el jugador de un turno y recalcula a quién le tocaba en los siguientes."""
    partida = session.get(Partida, partida_id)
    if not partida:
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    turno = session.get(Turno, datos.desde_turno_id)
    if not turno or turno.partida_id != partida_id:
        raise HTTPException(status_code=404, detail="Turno no encontrado")
    if datos.jugador_id not in _jugadores_de_partida(session, partida_id):
        raise HTTPException(status_code=400, detail="Ese jugador no está en la partida")

    _reset_y_replay(session, partida, reasignar=(turno.numero, datos.jugador_id))
    session.add(partida)
    session.commit()
    events.broadcast(partida_id)
    return _correccion(session, partida_id)


@router.post("/{partida_id}/turnos/{turno_id}/eliminar", response_model=Correccion)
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

    antes = _antes_de_corregir(session, partida)

    numero_eliminado = turno.numero
    saca = turno.jugador_id if numero_eliminado == 1 else None   # el saque sigue siendo suyo
    session.delete(turno)
    _renumerar(session, partida_id, numero_eliminado + 1, -1)

    # Resetear y replay
    ahora = _reset_y_replay(session, partida, saca)

    session.add(partida)
    session.commit()
    events.broadcast(partida_id)
    return _correccion(session, partida_id, _proponer_reasignacion(session, partida, antes, ahora))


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

    saca = turnos[0].jugador_id   # sigue sacando el mismo aunque se deshaga el saque

    # Borrar el último
    session.delete(turnos[-1])
    session.flush()

    # Resetear partida al estado inicial y hacer replay de los turnos restantes
    _reset_y_replay(session, partida, saca)

    session.add(partida)
    session.commit()
    events.broadcast(partida_id)
