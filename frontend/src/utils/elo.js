export const signoElo = c => (c > 0 ? `+${c}` : c < 0 ? `−${-c}` : '±0')
export const colorElo = c => (c > 0 ? '#86efac' : c < 0 ? '#fca5a5' : 'var(--text-dim)')

export const nComodines = n => `${n} ${n === 1 ? 'comodín' : 'comodines'}`

// «Pau y Patri juegan con 2 comodines»
export function textoVentaja(partida, jugadores) {
  const ids = partida.ventaja_equipo === 1 ? partida.equipo1_jugadores : partida.equipo2_jugadores
  const nombres = ids.map(id => jugadores.find(j => j.id === id)?.nombre ?? `#${id}`)
  return `⚖️ ${nombres.join(' y ')} ${ids.length > 1 ? 'juegan' : 'juega'} con ${nComodines(partida.ventaja_comodines)}`
}
