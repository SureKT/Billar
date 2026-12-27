"""Cámara de la mesa: si está emitiendo y si apunta los turnos ella sola.

La app no ve la cámara: el servicio vision/ le manda un latido cada pocos segundos y recibe
de vuelta lo que tiene que hacer. El ajuste se guarda en la DB; el latido, en memoria (un
solo worker, como events.py).
"""
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session

from app.database import get_session
from app.models import Camara, Partida

router = APIRouter(prefix="/api/camara", tags=["camara"])

CADUCA_S = 10.0   # sin latidos este tiempo, el servicio está caído


@dataclass
class _Latido:
    t: float = float("-inf")
    emitiendo: bool = False
    partida_id: Optional[int] = None   # partida que está siguiendo la cámara
    seguir: Optional[int] = None       # partida que se le ha pedido seguir ya empezada


_latido = _Latido()


class CamaraResponse(BaseModel):
    emitiendo: bool
    automatico: bool
    partida_id: Optional[int]   # partida que sigue (o que se le acaba de pedir que siga)


class AutomaticoUpdate(BaseModel):
    activo: bool
    partida_id: Optional[int] = None   # seguir esta partida desde ya, aunque no viera el saque


class LatidoCreate(BaseModel):
    emitiendo: bool
    partida_id: Optional[int] = None


class LatidoResponse(BaseModel):
    automatico: bool
    desde: Optional[datetime]
    seguir: Optional[int]


def _ajuste(session: Session) -> Camara:
    return session.get(Camara, 1) or Camara()


def _se_puede_seguir(partida: Optional[Partida]) -> bool:
    # Sin turnos no se engancha: el peloteo de antes del saque acabaría apuntado
    return (partida is not None and partida.estado == "en_curso" and partida.modalidad == "bola8"
            and len(partida.turnos) > 0)


def _respuesta(ajuste: Camara) -> CamaraResponse:
    return CamaraResponse(
        emitiendo=_latido.emitiendo and time.monotonic() - _latido.t < CADUCA_S,
        automatico=ajuste.automatico,
        partida_id=_latido.seguir or _latido.partida_id,
    )


@router.get("", response_model=CamaraResponse)
def ver_camara(session: Session = Depends(get_session)):
    return _respuesta(_ajuste(session))


@router.put("/automatico", response_model=CamaraResponse)
def cambiar_automatico(datos: AutomaticoUpdate, session: Session = Depends(get_session)):
    _latido.seguir = None
    if datos.activo and datos.partida_id is not None:
        partida = session.get(Partida, datos.partida_id)
        if not partida:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        if _se_puede_seguir(partida) and _latido.partida_id != partida.id:
            _latido.seguir = partida.id
    ajuste = _ajuste(session)
    if datos.activo and (not ajuste.automatico or _latido.seguir):
        ajuste.desde = datetime.now(timezone.utc).replace(tzinfo=None)
    ajuste.automatico = datos.activo
    session.add(ajuste)
    session.commit()
    session.refresh(ajuste)
    return _respuesta(ajuste)


@router.post("/latido", response_model=LatidoResponse)
def latido(datos: LatidoCreate, session: Session = Depends(get_session)):
    _latido.t, _latido.emitiendo, _latido.partida_id = time.monotonic(), datos.emitiendo, datos.partida_id
    if _latido.seguir is not None and (
            _latido.seguir == datos.partida_id or not _se_puede_seguir(session.get(Partida, _latido.seguir))):
        _latido.seguir = None
    ajuste = _ajuste(session)
    return LatidoResponse(automatico=ajuste.automatico, desde=ajuste.desde, seguir=_latido.seguir)
