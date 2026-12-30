// Cómo terminó la partida
export function textoMotivoFin(motivo) {
  return `${motivo.por_falta ? '⚠ ' : ''}${motivo.texto}`
}

// Bajo «Gana X»: la falta la cometió quien perdió y hay que decirlo, o parece del ganador
export function motivoBajoGanador(motivo) {
  return textoMotivoFin(motivo) + (motivo.por_falta ? ' del rival' : '')
}
