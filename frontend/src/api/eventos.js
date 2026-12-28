// Cambios de una partida en directo (SSE).
//   onCambio: la partida ha cambiado (o se acaba de reconectar: pudo cambiar mientras tanto)
//   onTurno:  la cámara acaba de apuntar este turno
//   onTiro:   la cámara acaba de guardar un tiro (posiciones de las bolas)
export function escucharPartida(id, { onCambio, onTurno, onTiro }) {
  let es, reintento
  function abrir() {
    es = new EventSource(`/api/partidas/${id}/eventos`)
    es.onmessage = ({ data }) => {
      if (data[0] !== '{') { onCambio?.(); return }
      const { turno, tiro } = JSON.parse(data)
      if (turno) onTurno?.(turno)
      if (tiro) onTiro?.(tiro)
    }
    // El navegador reconecta solo, salvo cuando da la conexión por cerrada (app reiniciándose)
    es.onerror = () => { if (es.readyState === EventSource.CLOSED) reintento = setTimeout(abrir, 5000) }
  }
  abrir()
  return () => { clearTimeout(reintento); es.close() }
}
