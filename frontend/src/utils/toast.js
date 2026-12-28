import { nombresFaltas } from './faltas'

const listeners = new Set()

// msg: string para tipos 'error'/'success'; objeto para 'logro' (toastLogrosNuevos) y 'turno' (toastTurno)
export function showToast(msg, type = 'error', duration = 3000) {
  const id = Date.now() + Math.random()
  listeners.forEach(fn => fn({ id, msg, type, duration }))
}

export function subscribeToast(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

// Turno que acaba de apuntar la cámara: quién, qué ha pasado y a quién le toca.
export function toastTurno(turno, { partida, jugadores, faltas }) {
  const nombre = id => jugadores.find(j => j.id === id)?.nombre ?? `#${id}`
  const deFalta = nombresFaltas(turno, faltas)
  // La falta se distingue sin mirar. El navegador no deja vibrar hasta que se toca la página
  if (navigator.userActivation?.hasBeenActive ?? true) navigator.vibrate?.(deFalta.length ? [40, 80, 40] : 40)
  showToast({
    numero: turno.numero,
    nombre: nombre(turno.jugador_id),
    equipo: partida.equipo1_jugadores.includes(turno.jugador_id) ? 1 : 2,
    bolas: turno.bolas_metidas,
    faltas: deFalta,
    sigue: turno.partida_finalizada
      ? `🏆 gana ${partida[`equipo${turno.ganador_equipo}_nombre`] || `Equipo ${turno.ganador_equipo}`}`
      : turno.repite ? 'repite'
      : `tira ${nombre(turno.siguiente_jugador_id)}${turno.bola_en_mano_siguiente ? ' · en mano' : ''}`,
  }, 'turno', 5000)
}

// Pinta los logros recién desbloqueados (formato backend LogroNuevo).
// Fuente única — usado tras registrar turno y tras crear partida.
export function toastLogrosNuevos(lista, duration = 5000) {
  if (!lista?.length) return
  for (const l of lista) {
    const nivelLabel = l.nivel
      ? `${l.nivel_emoji ?? ''} ${l.nivel.charAt(0).toUpperCase() + l.nivel.slice(1)}`.trim()
      : null
    showToast({
      quien: l.jugador_nombre,
      emoji: l.icono,
      nombre: l.nombre,
      nivel: nivelLabel,
      umbral: l.umbral ?? null,
      descripcion: l.descripcion,
    }, 'logro', duration)
  }
}
