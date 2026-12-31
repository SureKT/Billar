import { colorJugador, fechaCorta } from './StatPrimitives'
import LineChart from './LineChart'
import PuntosElo from '../PuntosElo'
import { signoElo, colorElo } from '../../utils/elo'

const INICIAL = 1000
const ULTIMAS = 5

// Nivel de cada jugador, ya ordenado por la API, y cómo ha ido cambiando partida a partida.
export default function RankingElo({ elo, jugadores, partidas, desktop }) {
  const porId = new Map(jugadores.map((j, i) => [j.id, { ...j, color: colorJugador(j, i) }]))
  const fecha = new Map(partidas.map(p => [p.id, p.fecha]))
  const grupos = []
  for (const e of elo) if (porId.has(e.jugador_id)) (grupos[e.grupo] ??= []).push(e)
  const visibles = grupos.filter(Boolean)
  if (!visibles.length) return null

  return (
    <div className="card" style={{ padding: '12px 14px', display: 'grid', gap: 12 }}>
      <div>
        <p style={{ fontSize: 13, fontWeight: 700 }}>📶 Elo</p>
        <p style={{ fontSize: 11, color: 'var(--text-dim)', lineHeight: 1.45 }}>
          Se empieza en {INICIAL} y ganar a alguien mejor suma más. Cuentan siempre todas las partidas; +/− es lo de sus últimas {ULTIMAS}.
        </p>
      </div>
      {visibles.map((filas, g) => (
        <div key={filas[0].grupo} style={{ display: 'grid', gap: 10, ...(g > 0 && { borderTop: '1px solid var(--border)', paddingTop: 12 }) }}>
          {g > 0 && (
            <p style={{ fontSize: 11, color: 'var(--text-dim)', lineHeight: 1.45 }}>
              {filas.map(e => porId.get(e.jugador_id).nombre).join(' y ')} solo han jugado entre ellos: sus puntos no se comparan con los de arriba.
            </p>
          )}
          <div style={{
            display: 'grid', gap: desktop ? 20 : 10, alignItems: 'center',
            gridTemplateColumns: desktop ? 'minmax(260px, 1fr) 2fr' : 'minmax(0, 1fr)',
          }}>
            <div style={{ display: 'grid', gap: 8 }}>
              {filas.map((e, i) => <Fila key={e.jugador_id} e={e} puesto={i + 1} jugador={porId.get(e.jugador_id)} />)}
            </div>
            <Evolucion filas={filas} porId={porId} fecha={fecha} viewW={desktop ? 640 : 380} />
          </div>
        </div>
      ))}
    </div>
  )
}

function Fila({ e, puesto, jugador }) {
  const reciente = e.historial.slice(-ULTIMAS).reduce((s, h) => s + h.cambio, 0)
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <span style={{ width: 14, fontSize: 12, color: 'var(--text-dim)', textAlign: 'center' }}>{puesto}</span>
      <span style={{ width: 8, height: 8, borderRadius: '50%', flexShrink: 0, background: jugador.color }} />
      <span style={{ flex: 1, minWidth: 0, fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {jugador.nombre}
        <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--text-dim)' }}>
          {' '}· {e.historial.length} {e.historial.length === 1 ? 'partida' : 'partidas'}
        </span>
      </span>
      <span title={`En sus últimas ${ULTIMAS} partidas`} style={{ fontSize: 12, fontWeight: 700, color: colorElo(reciente), fontVariantNumeric: 'tabular-nums' }}>
        {signoElo(reciente)}
      </span>
      <span style={{ minWidth: 44, textAlign: 'right' }}><PuntosElo elo={e} size={15} color="var(--text)" /></span>
    </div>
  )
}

// Eje X por partida jugada, no por fecha: entre julio y diciembre no se jugó y se comería la gráfica
function Evolucion({ filas, porId, fecha, viewW }) {
  const partidas = [...new Map(filas.flatMap(e => e.historial.map(h => [h.partida_id, h.orden])))].sort((a, b) => a[1] - b[1])
  const x = new Map(partidas.map(([id], i) => [id, i + 1]))
  const extremo = id => (fecha.has(id) ? fechaCorta(fecha.get(id)) : '')
  const series = filas.map(e => ({
    nombre: porId.get(e.jugador_id).nombre,
    color: porId.get(e.jugador_id).color,
    puntos: [{ t: x.get(e.historial[0].partida_id) - 1, y: INICIAL }, ...e.historial.map(h => ({ t: x.get(h.partida_id), y: h.puntos }))],
  }))
  return (
    <LineChart series={series} viewW={viewW} base={INICIAL} leyenda={false}
      extremos={[extremo(partidas[0][0]), extremo(partidas.at(-1)[0])]} />
  )
}
