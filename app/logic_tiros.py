"""Relación entre los tiros que vio la cámara y los turnos de la partida."""
from app.models import Tiro, Turno

# Coste de cada decisión al alinear las dos listas. Emparejar un turno con un tiro de otras
# bolas (la cámara o la persona se equivocó) es mejor que dejar sueltos los dos.
DISTINTAS = 1.0
SUELTO = 1.1
SUELTO_SIN_TIRO = 0.3
# Faltas que se cometen sin tirar: es normal que ese turno no tenga tiro
FALTAS_SIN_TIRO = {"Tocar bolas con cuerpo/taco", "Pie en el suelo", "Bolas en movimiento"}


def emparejar(tiros: list[Tiro], turnos: list[Turno], faltas: dict[int, str]) -> dict[int, int]:
    """{tiro.id: turno.id}. Respeta los enlaces explícitos y alinea el resto en orden.

    Se calcula al listar en vez de guardarse: así sigue bien al editar, insertar o borrar
    turnos, sin tener que mantener los enlaces.
    """
    tiros = sorted(tiros, key=lambda t: t.inicio)
    turnos = sorted(turnos, key=lambda t: t.numero)
    ids = {t.id for t in turnos}
    fijos = {t.id: t.turno_id for t in tiros if t.turno_id in ids}
    con_tiro = set(fijos.values())

    def pareja(tiro: Tiro, turno: Turno) -> float:
        if tiro.id in fijos or turno.id in con_tiro:
            return -100.0 if fijos.get(tiro.id) == turno.id else 1000.0
        return 0.0 if sorted(tiro.metidas) == sorted(turno.bolas_metidas) else DISTINTAS

    def suelto(turno: Turno) -> float:
        sin_tiro = not turno.bolas_metidas and any(faltas.get(f) in FALTAS_SIN_TIRO for f in turno.faltas_ids)
        return SUELTO_SIN_TIRO if sin_tiro else SUELTO

    n, m = len(tiros), len(turnos)
    coste = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n, -1, -1):
        for j in range(m, -1, -1):
            if i < n and j < m:
                coste[i][j] = min(pareja(tiros[i], turnos[j]) + coste[i + 1][j + 1],
                                  SUELTO + coste[i + 1][j], suelto(turnos[j]) + coste[i][j + 1])
            elif i < n:
                coste[i][j] = SUELTO + coste[i + 1][j]
            elif j < m:
                coste[i][j] = suelto(turnos[j]) + coste[i][j + 1]

    res, i, j = {}, 0, 0
    while i < n and j < m:
        if coste[i][j] == pareja(tiros[i], turnos[j]) + coste[i + 1][j + 1]:
            res[tiros[i].id] = turnos[j].id
            i, j = i + 1, j + 1
        elif coste[i][j] == SUELTO + coste[i + 1][j]:
            i += 1
        else:
            j += 1
    return res
