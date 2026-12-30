import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client'
import { BolaPool } from '../Bola'
import { signoAura, colorAura } from '../../utils/aura'

// Lo que dio y quitó aura en la partida, por jugador. `version` cambia al corregir turnos.
export default function AuraPartida({ partida, jugadores, tiros, version }) {
  const navigate = useNavigate()
  const [detalle, setDetalle] = useState(null)

  useEffect(() => {
    let vigente = true
    api.getAuraPartida(partida.id).then(d => { if (vigente) setDetalle(d) }).catch(() => {})
    return () => { vigente = false }
  }, [partida.id, version])

  if (!detalle) return null    // no la grabó la cámara

  const conVideo = new Set((tiros ?? []).filter(t => t.clip).map(t => t.id))
  const filas = [...partida.equipo1_jugadores, ...partida.equipo2_jugadores].map(jid => {
    const suyos = detalle.filter(a => a.jugador_id === jid)
    const total = suyos.reduce((s, a) => s + a.puntos, 0)
    // Los tiros, uno a uno (tienen vídeo); lo demás, junto por motivo
    const pills = suyos.filter(a => a.tiro_id).sort((a, b) => b.puntos - a.puntos)
    const grupos = new Map()
    for (const a of suyos.filter(a => !a.tiro_id)) {
      const g = grupos.get(a.motivo) ?? { motivo: a.motivo, puntos: 0, veces: 0 }
      g.puntos += a.puntos
      g.veces += 1
      grupos.set(a.motivo, g)
    }
    return { jid, total, pills: [...pills, ...[...grupos.values()].sort((a, b) => b.puntos - a.puntos)] }
  }).sort((a, b) => b.total - a.total)

  return (
    <div style={{ background: 'rgba(0,0,0,.2)', borderRadius: 10, overflow: 'hidden' }}>
      <div style={{
        padding: '6px 10px', borderBottom: '1px solid rgba(255,255,255,.07)',
        fontSize: 10, color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em',
      }}>✨ Aura · tiros innecesariamente difíciles</div>
      {filas.map(({ jid, total, pills }) => (
        <div key={jid} style={{ padding: '8px 10px', borderBottom: '1px solid rgba(255,255,255,.04)' }}>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
            <span style={{
              flex: 1, minWidth: 0, fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
              color: partida.equipo1_jugadores.includes(jid) ? 'var(--team1)' : 'var(--team2)',
            }}>{jugadores.find(j => j.id === jid)?.nombre ?? `#${jid}`}</span>
            <span style={{ fontSize: 15, fontWeight: 800, fontVariantNumeric: 'tabular-nums', color: colorAura(total) }}>
              {signoAura(total)}
            </span>
          </div>
          {pills.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 5 }}>
              {pills.map(a => {
                const video = conVideo.has(a.tiro_id)
                const Etiqueta = video ? 'button' : 'span'
                return (
                  <Etiqueta
                    key={a.tiro_id ?? a.motivo}
                    {...(video && {
                      onClick: () => navigate(`/partida/${partida.id}/video?tiro=${a.tiro_id}`),
                      'aria-label': `Ver el tiro a la ${a.bola}, turno ${a.turno}`,
                    })}
                    title={a.tiro_id ? `${a.motivo}${a.bandas ? ` a ${a.bandas} ${a.bandas === 1 ? 'banda' : 'bandas'}` : ''} · turno ${a.turno}` : a.motivo}
                    style={{
                      display: 'inline-flex', alignItems: 'center', gap: 4, borderRadius: 8,
                      padding: video ? '6px 9px' : '3px 8px', fontSize: 11, fontWeight: 600,
                      background: 'rgba(255,255,255,.06)', border: '1px solid rgba(255,255,255,.08)', color: 'var(--text)',
                    }}
                  >
                    {a.tiro_id ? <><BolaPool numero={a.bola} size={18} />{a.bandas > 0 && (a.bandas === 1 ? 'banda' : `${a.bandas} bandas`)}</> : <>{a.motivo}{a.veces > 1 && ` ×${a.veces}`}</>}
                    <span style={{ color: colorAura(a.puntos), fontVariantNumeric: 'tabular-nums' }}>{signoAura(a.puntos)}</span>
                    {video && <span style={{ color: 'var(--accent)' }}>▶</span>}
                  </Etiqueta>
                )
              })}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
