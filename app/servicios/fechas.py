"""Fechas que llegan por la API."""
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def _a_utc(d: datetime) -> datetime:
    """La DB guarda UTC sin zona: comparar con una fecha con zona daría error."""
    return d if d.tzinfo is None else d.astimezone(timezone.utc).replace(tzinfo=None)


FechaUTC = Annotated[datetime, AfterValidator(_a_utc)]
