import { useState, useEffect } from 'react'
import { api } from '../../api/client'
import { signoElo, colorElo } from '../../utils/elo'

// Lo que ganó o perdió cada uno en la partida. `version` cambia al corregir turnos.
export default function EloPartida({ partida, jugadores, version }) {
  const [elo, setElo] = useState(null)

  useEffect(() => {
    let vigente = true
    api.getElo().then(d => { if (vigente) setElo(d) }).catch(() => {})
    return () => { vigente = false }
  }, [partida.id, version])

  const filas = [...partida.equipo1_jugadores, ...partida.equipo2_jugadores]
    .map(jid => ({ jid, c: elo?.find(e => e.jugador_id === jid)?.historial.find(h => h.partida_id === partida.id) }))
    .filter(f => f.c)
    .sort((a, b) => b.c.cambio - a.c.cambio)
  if (!filas.length) return null

  return (
    <div style={{ background: 'rgba(0,0,0,.2)', borderRadius: 10, padding: '8px 10px', display: 'flex', flexWrap: 'wrap', gap: '4px 14px', alignItems: 'baseline' }}>
      <span style={{ fontSize: 10, color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em' }}>📶 Elo</span>
      {filas.map(({ jid, c }) => (
        <span key={jid} style={{ fontSize: 13, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          <span style={{ fontWeight: 600, color: partida.equipo1_jugadores.includes(jid) ? 'var(--team1)' : 'var(--team2)' }}>
            {jugadores.find(j => j.id === jid)?.nombre ?? `#${jid}`}
          </span>
          {' '}{c.puntos}{' '}
          <span style={{ fontWeight: 700, color: colorElo(c.cambio) }}>{signoElo(c.cambio)}</span>
        </span>
      ))}
    </div>
  )
}
