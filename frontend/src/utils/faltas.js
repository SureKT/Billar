// Las pone la app sola (según las bolas o la racha): no se eligen a mano
export const FALTAS_AUTO = ['Blanca dentro (Scratch)', 'Bola 8 ilegal', 'Tres faltas consecutivas']

// Todas las faltas de un turno, primero la que cuenta para la partida
export function nombresFaltas(turno, faltas) {
  const ids = new Set([turno?.falta_id, ...(turno?.faltas_ids ?? [])].filter(Boolean))
  return [...ids].map(id => faltas.find(f => f.id === id)?.nombre ?? 'Falta')
}

// Bolas que cayeron en un turno. La 9 metida con falta vuelve a la mesa y el turno no la guarda,
// pero al corregirlo hay que mandarla: si se quita la falta, esa 9 gana la partida.
export function bolasCaidas(turno) {
  return [...(turno?.bolas_metidas ?? []), ...(turno?.es_respot ? [9] : [])]
}

// Faltas de un turno que puso una persona (o la cámara); las automáticas se vuelven a deducir al guardar
export function faltasApuntadas(turno, faltas) {
  const auto = (faltas ?? []).filter(f => FALTAS_AUTO.includes(f.nombre)).map(f => f.id)
  const ids = turno.faltas_ids?.length ? turno.faltas_ids : [turno.falta_id].filter(Boolean)
  return ids.filter(f => !auto.includes(f))
}
