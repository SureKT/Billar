"""Tiros vistos por la cámara: datos y vídeo de cada uno. Los escribe el servicio vision/."""
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import delete, event, update
from sqlalchemy.orm import Session as SASession, object_session
from sqlmodel import Session, select

from app import events
from app.database import get_session
from app.logic_tiros import emparejar
from app.models import Falta, Partida, Tiro, Turno

router = APIRouter(prefix="/api", tags=["tiros"])

CLIPS_DIR = Path(os.getenv("CLIPS_DIR", "./clips"))
CLIP_MAX = 20 * 1024 * 1024   # un clip normal ocupa 0,5 MB


def _ruta(tiro: Tiro) -> Path:
    return CLIPS_DIR / str(tiro.partida_id) / f"{tiro.id}.mp4"


# ── Sin restos al borrar ──────────────────────────────────────────────────────
# Turnos y partidas se borran desde varios sitios (deshacer, eliminar, torneos, jugadores)
# y SQLite reutiliza el último id: un enlace viejo acabaría en un turno que no es el suyo.

@event.listens_for(Turno, "before_delete")
def _soltar_turno(_mapper, conn, turno: Turno) -> None:
    conn.execute(update(Tiro).where(Tiro.turno_id == turno.id).values(turno_id=None))


@event.listens_for(Partida, "before_delete")
def _borrar_tiros(_mapper, conn, partida: Partida) -> None:
    conn.execute(delete(Tiro).where(Tiro.partida_id == partida.id))
    object_session(partida).info.setdefault("clips_a_borrar", []).append(partida.id)


@event.listens_for(SASession, "after_commit")
def _borrar_clips(session) -> None:
    for partida_id in session.info.pop("clips_a_borrar", []):
        shutil.rmtree(CLIPS_DIR / str(partida_id), ignore_errors=True)


@event.listens_for(SASession, "after_rollback")
def _conservar_clips(session) -> None:
    session.info.pop("clips_a_borrar", None)


# ── API ───────────────────────────────────────────────────────────────────────

class TiroCreate(BaseModel):
    inicio: datetime
    duracion: float
    antelacion: float = 0
    turno_id: Optional[int] = None
    saque: bool = False
    metidas: list[int] = []
    toca: Optional[int] = None
    toca_segura: bool = False
    antes: dict[int, tuple[float, float]] = {}
    despues: dict[int, tuple[float, float]] = {}
    bandas_blanca: Optional[int] = None
    entradas: dict[int, tuple[int, int]] = {}   # bola metida → bandas, tronera


class TiroResponse(BaseModel):
    id: int
    turno_id: Optional[int]
    inicio: datetime
    duracion: float
    antelacion: float
    saque: bool
    metidas: list[int]
    toca: Optional[int]
    toca_segura: bool
    clip: Optional[str]   # URL del vídeo, null si aún no ha llegado


def _respuesta(t: Tiro, turno_id: Optional[int]) -> TiroResponse:
    return TiroResponse(
        id=t.id, turno_id=turno_id, inicio=t.inicio, duracion=t.duracion, antelacion=t.antelacion,
        saque=t.saque, metidas=t.metidas, toca=t.toca, toca_segura=t.toca_segura,
        clip=f"/api/tiros/{t.id}/clip" if t.clip else None,
    )


@router.get("/partidas/{partida_id}/tiros", response_model=list[TiroResponse])
def listar_tiros(partida_id: int, session: Session = Depends(get_session)):
    if not session.get(Partida, partida_id):
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    tiros = session.exec(select(Tiro).where(Tiro.partida_id == partida_id).order_by(Tiro.inicio)).all()
    if not tiros:
        return []
    turnos = session.exec(select(Turno).where(Turno.partida_id == partida_id)).all()
    faltas = {f.id: f.nombre for f in session.exec(select(Falta)).all()}
    turno_de = emparejar(tiros, turnos, faltas)
    return [_respuesta(t, turno_de.get(t.id)) for t in tiros]


class UltimoTiro(TiroResponse):
    bolas: dict[int, tuple[float, float]]   # cómo quedó la mesa, en fracción del tapete


@router.get("/partidas/{partida_id}/tiros/ultimo", response_model=Optional[UltimoTiro])
def ultimo_tiro(partida_id: int, session: Session = Depends(get_session)):
    """Para el modo TV: vídeo del último tiro y dónde quedaron las bolas."""
    tiros = listar_tiros(partida_id, session)
    if not tiros:
        return None
    tiro = session.get(Tiro, tiros[-1].id)
    return UltimoTiro(**tiros[-1].model_dump(), bolas=json.loads(tiro.despues_json or "{}"))


@router.post("/partidas/{partida_id}/tiros", response_model=TiroResponse, status_code=201)
def guardar_tiro(partida_id: int, datos: TiroCreate, session: Session = Depends(get_session)):
    if not session.get(Partida, partida_id):
        raise HTTPException(status_code=404, detail="Partida no encontrada")
    if datos.turno_id is not None:
        turno = session.get(Turno, datos.turno_id)
        if not turno or turno.partida_id != partida_id:
            raise HTTPException(status_code=404, detail="Turno no encontrado")
    inicio = datos.inicio
    if inicio.tzinfo is not None:   # la DB guarda UTC sin zona
        inicio = inicio.astimezone(timezone.utc).replace(tzinfo=None)

    # Reenviar el mismo tiro lo actualiza en vez de duplicarlo
    margen = timedelta(seconds=1)
    tiro = session.exec(select(Tiro).where(
        Tiro.partida_id == partida_id, Tiro.inicio > inicio - margen, Tiro.inicio < inicio + margen,
    )).first() or Tiro(partida_id=partida_id, inicio=inicio, duracion=datos.duracion)
    tiro.inicio, tiro.duracion, tiro.antelacion = inicio, datos.duracion, datos.antelacion
    tiro.turno_id, tiro.saque = datos.turno_id, datos.saque
    tiro.toca, tiro.toca_segura = datos.toca, datos.toca_segura
    tiro.metidas_json = json.dumps(sorted(datos.metidas))
    tiro.antes_json, tiro.despues_json = json.dumps(datos.antes), json.dumps(datos.despues)
    tiro.bandas_blanca, tiro.entradas_json = datos.bandas_blanca, json.dumps(datos.entradas)
    session.add(tiro)
    session.commit()
    session.refresh(tiro)
    # Para el modo TV, que mueve las bolas sin esperar al vídeo; la partida no ha cambiado
    events.enviar(partida_id, json.dumps({"tiro": tiro.id}))
    return _respuesta(tiro, tiro.turno_id)


class Rebotes(BaseModel):
    bandas_blanca: Optional[int] = None
    entradas: dict[int, tuple[int, int]] = {}


@router.put("/tiros/{tiro_id}/rebotes", status_code=204)
def guardar_rebotes(tiro_id: int, datos: Rebotes, session: Session = Depends(get_session)):
    """Para los tiros grabados antes de que la cámara mirara las bandas (vision/repasar_clips.py)."""
    tiro = session.get(Tiro, tiro_id)
    if not tiro:
        raise HTTPException(status_code=404, detail="Tiro no encontrado")
    tiro.bandas_blanca, tiro.entradas_json = datos.bandas_blanca, json.dumps(datos.entradas)
    session.add(tiro)
    session.commit()


@router.put("/tiros/{tiro_id}/clip", status_code=204)
async def subir_clip(tiro_id: int, request: Request, session: Session = Depends(get_session)):
    """Cuerpo = el mp4 tal cual."""
    tiro = session.get(Tiro, tiro_id)
    if not tiro:
        raise HTTPException(status_code=404, detail="Tiro no encontrado")
    datos = bytearray()
    async for trozo in request.stream():
        datos += trozo
        if len(datos) > CLIP_MAX:
            raise HTTPException(status_code=413, detail="Clip demasiado grande")
    if datos[4:8] != b"ftyp":
        raise HTTPException(status_code=400, detail="No es un vídeo mp4")
    ruta = _ruta(tiro)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_bytes(datos)
    tmp.replace(ruta)   # nunca se sirve un vídeo a medias
    tiro.clip = True
    session.add(tiro)
    session.commit()
    events.broadcast(tiro.partida_id)


@router.get("/tiros/{tiro_id}/clip")
def ver_clip(tiro_id: int, session: Session = Depends(get_session)):
    tiro = session.get(Tiro, tiro_id)
    if not tiro or not tiro.clip or not _ruta(tiro).is_file():
        raise HTTPException(status_code=404, detail="Vídeo no encontrado")
    # FileResponse atiende Range: sin eso iOS no reproduce y no se puede saltar
    return FileResponse(_ruta(tiro), media_type="video/mp4", headers={"Cache-Control": "max-age=86400"})
