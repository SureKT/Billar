import { useApi } from '../../hooks/useApi'
import { api } from '../../api/client'
import Chip from '../Chip'
import { nComodines } from '../../utils/elo'

const pct = p => Math.round(p * 100)

// Quién es favorito y cuántos comodines lo igualarían. Solo sugiere: por defecto se juega sin ventaja.
export default function VentajaSugerida({ equipo1, equipo2, nombresDe, comodines, onElegir }) {
  const { data: v } = useApi(() => api.getVentaja(equipo1, equipo2), [equipo1.join(','), equipo2.join(',')])
  if (!v) return null

  const nota = v.faltan.length > 0
    ? `Sin pronóstico: ${nombresDe(v.faltan)} aún no ${v.faltan.length > 1 ? 'tienen' : 'tiene'} ${v.min_partidas} partidas.`
    : v.prob_equipo1 == null ? 'Sin pronóstico: no hay partidas que comparen a estos jugadores.' : null
  if (nota) return <p style={{ fontSize: 12, color: 'var(--text-dim)', padding: '0 4px' }}>⚖️ {nota}</p>

  const p1 = pct(v.probs[comodines])
  const flojo = nombresDe(v.equipo === 1 ? equipo1 : equipo2)
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 13, fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>
        <span style={{ color: 'var(--team1)' }}>{nombresDe(equipo1)} {p1}%</span>
        <span style={{ color: 'var(--team2)', textAlign: 'right' }}>{100 - p1}% {nombresDe(equipo2)}</span>
      </div>
      <div style={{ display: 'flex', height: 6, borderRadius: 3, overflow: 'hidden', background: 'var(--team2)' }}>
        <div style={{ width: `${p1}%`, background: 'var(--team1)', transition: 'width .3s ease' }} />
      </div>
      {v.comodines === 0 ? (
        <p style={{ fontSize: 12, color: 'var(--text-dim)' }}>Igualada: no hace falta ventaja.</p>
      ) : (
        <>
          <p style={{ fontSize: 12, color: 'var(--text-dim)', lineHeight: 1.45 }}>
            Para igualarla, <strong style={{ color: 'var(--text)' }}>{flojo}</strong> con {nComodines(v.comodines)}: antes de
            un tiro suyo, coloca la blanca donde quiera.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {v.probs.map((_, n) => (
              <Chip
                key={n} activo={comodines === n} onClick={() => onElegir(v.equipo, n)}
                label={n === 0 ? 'Sin ventaja' : n === v.comodines ? `⚖️ ${n}` : `${n}`}
              />
            ))}
          </div>
        </>
      )}
    </div>
  )
}
