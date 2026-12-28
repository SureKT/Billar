import { useState } from 'react'

const MAX = 8

// Tras corregir un turno, los siguientes pueden no ser de quien los tiene apuntados.
export default function PreguntaReasignar({ propuesta, partida, jugadores, onReasignar, onDejar }) {
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState(null)
  const { cambios, ganador_equipo: ganador } = propuesta
  const nombre = id => jugadores.find(j => j.id === id)?.nombre ?? `#${id}`

  const resultado = ganador === partida.ganador_equipo ? null
    : ganador ? `Ganaría ${partida[`equipo${ganador}_nombre`] || `Equipo ${ganador}`}`
    : 'La partida seguiría en curso'

  async function reasignar() {
    setGuardando(true); setError(null)
    try {
      await onReasignar(cambios[0])
    } catch (e) {
      setError(e.message)
      setGuardando(false)
    }
  }

  return (
    <div role="alertdialog" aria-label="Reasignar turnos" style={{
      display: 'flex', flexDirection: 'column', gap: 8, padding: '10px 12px', borderRadius: 8,
      background: 'var(--surface2)', border: '1px solid rgba(245,158,11,.5)',
      boxShadow: '0 4px 16px rgba(0,0,0,.4)',
    }}>
      <p style={{ margin: 0, fontSize: 13, fontWeight: 600 }}>
        {cambios.length === 1 ? 'Con la corrección, este turno era de:' : 'Con la corrección, estos turnos eran de:'}
      </p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 12px', fontSize: 13, fontWeight: 700 }}>
        {cambios.slice(0, MAX).map(c => (
          <span key={c.turno_id} style={{ whiteSpace: 'nowrap', color: `var(--team${partida.equipo1_jugadores.includes(c.jugador_id) ? 1 : 2})` }}>
            <span style={{ color: 'var(--text-dim)', fontWeight: 400 }}>#{c.numero} </span>{nombre(c.jugador_id)}
          </span>
        ))}
        {cambios.length > MAX && <span style={{ color: 'var(--text-dim)', fontWeight: 400 }}>y {cambios.length - MAX} más</span>}
      </div>
      {resultado && <p style={{ margin: 0, fontSize: 13, fontWeight: 600, color: '#fbbf24' }}>{resultado}</p>}
      {error && <p style={{ margin: 0, fontSize: 12, color: '#fca5a5' }}>⚠ {error}</p>}
      <div style={{ display: 'flex', gap: 8 }}>
        <button className="btn btn-primary" onClick={reasignar} disabled={guardando} style={{ flex: 1, padding: 8, fontSize: 13 }}>
          {guardando ? '…' : '✓ Reasignar'}
        </button>
        <button className="btn btn-ghost" onClick={onDejar} disabled={guardando} style={{ padding: '8px 14px', fontSize: 13 }}>
          Dejar así
        </button>
      </div>
    </div>
  )
}
