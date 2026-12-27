// Las pone la app sola (según las bolas o la racha): no se eligen a mano
export const FALTAS_AUTO = ['Blanca dentro (Scratch)', 'Bola 8 ilegal', 'Tres faltas consecutivas']

// Todas las faltas de un turno, primero la que cuenta para la partida
export function nombresFaltas(turno, faltas) {
  const ids = new Set([turno?.falta_id, ...(turno?.faltas_ids ?? [])].filter(Boolean))
  return [...ids].map(id => faltas.find(f => f.id === id)?.nombre ?? 'Falta')
}
