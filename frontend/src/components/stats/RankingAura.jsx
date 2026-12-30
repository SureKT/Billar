import { colorJugador } from './StatPrimitives'
import { BolaPool } from '../Bola'
import { signoAura, colorAura } from '../../utils/aura'

// Ranking de aura, ya ordenado por la API. Aparte de las estadísticas serias.
export default function RankingAura({ aura, jugadores, numeroPartida, onVerTiro }) {
  const porId = new Map(jugadores.map((j, i) => [j.id, { jugador: j, i }]))
  const filas = aura.filter(f => porId.has(f.jugador_id))
  if (!filas.length) return null

  return (
    <div className="card" style={{ padding: '12px 14px', display: 'grid', gap: 10 }}>
      <div>
        <p style={{ fontSize: 13, fontWeight: 700 }}>✨ Aura</p>
        <p style={{ fontSize: 11, color: 'var(--text-dim)', lineHeight: 1.45 }}>
          Meter la difícil teniendo una fácil. Las faltas restan. Solo partidas con cámara.
        </p>
      </div>
      {filas.map(({ jugador_id, puntos, titulo, partidas, mejor_tiro: t }) => {
        const { jugador, i } = porId.get(jugador_id)
        return (
          <div key={jugador_id} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', flexShrink: 0, background: colorJugador(jugador, i) }} />
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: 'block', fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {jugador.nombre}
              </span>
              <span style={{ fontSize: 11, color: 'var(--text-dim)' }}>
                {titulo} · {partidas} {partidas === 1 ? 'partida' : 'partidas'}
              </span>
            </span>
            {t && (
              <button
                className="hoverable" onClick={() => onVerTiro(t)}
                title={`Mejor tiro: partida #${numeroPartida(t.partida_id)}, turno ${t.turno}`}
                aria-label={`Ver el mejor tiro de ${jugador.nombre}`}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 5, flexShrink: 0, cursor: 'pointer',
                  background: 'var(--surface2)', border: 'none', borderRadius: 8, padding: '7px 9px', color: 'var(--text)',
                  fontSize: 11, fontWeight: 600, fontVariantNumeric: 'tabular-nums',
                }}
              >
                <BolaPool numero={t.bola} size={18} />{signoAura(t.puntos)}
                <span style={{ color: 'var(--accent)' }}>▶</span>
              </button>
            )}
            <span style={{
              minWidth: 56, textAlign: 'right', fontSize: 15, fontWeight: 800,
              fontVariantNumeric: 'tabular-nums', color: colorAura(puntos),
            }}>{signoAura(puntos)}</span>
          </div>
        )
      })}
    </div>
  )
}
