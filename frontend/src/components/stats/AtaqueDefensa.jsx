import { colorJugador } from './StatPrimitives'

const DEJA = '#fb923c'
const VISITAS_MIN = 20     // con menos, el dato aún baila mucho: se muestra atenuado

const dec = v => v.toFixed(2)
const porciento = v => `${Math.round(v * 100)}%`
const signo = v => `${v > 0 ? '+' : v < 0 ? '−' : ''}${dec(Math.abs(v))}`
// Solo hay color si la diferencia es mayor de lo que explica la suerte
const colorSigno = (v, margen) => (margen == null || Math.abs(v) <= margen ? 'var(--text)' : v > 0 ? '#4ade80' : '#f87171')

const cabecera = { fontSize: 10, color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em' }
const nota = { fontSize: 11, color: 'var(--text-dim)', lineHeight: 1.45 }
const num = { fontVariantNumeric: 'tabular-nums' }

function Nombre({ jugador, i }) {
  return (
    <span style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
      <span style={{ width: 8, height: 8, borderRadius: '50%', flexShrink: 0, background: colorJugador(jugador, i) }} />
      <span style={{ fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {jugador.nombre}
      </span>
    </span>
  )
}

// Media barra que crece desde el centro: a la izquierda lo que deja, a la derecha lo que mete
function Lado({ valor, max, color, izquierda }) {
  return (
    <div style={{ display: 'flex', flexDirection: izquierda ? 'row-reverse' : 'row', alignItems: 'center', gap: 6, minWidth: 0 }}>
      <div style={{ flex: 1, display: 'flex', justifyContent: izquierda ? 'flex-end' : 'flex-start' }}>
        <div style={{
          height: 10, width: `${(valor / max) * 100}%`, minWidth: 2, background: color,
          borderRadius: izquierda ? '3px 0 0 3px' : '0 3px 3px 0',
        }} />
      </div>
      <span style={{ ...num, fontSize: 12, width: 28, textAlign: izquierda ? 'right' : 'left' }}>{dec(valor)}</span>
    </div>
  )
}

const FILA_BALANCE = { display: 'grid', gridTemplateColumns: 'minmax(64px, 96px) 1fr 1fr 56px', columnGap: 8, alignItems: 'center' }

function Balance({ filas }) {
  const max = Math.max(...filas.flatMap(f => [f.ataque, f.encaja]), 0.01)
  return (
    <div style={{ display: 'grid', rowGap: 8 }}>
      <div style={{ ...FILA_BALANCE, ...cabecera }}>
        <span />
        <span style={{ textAlign: 'right' }}>Deja al rival</span>
        <span>Mete</span>
        <span style={{ textAlign: 'right' }}>Balance</span>
      </div>
      {filas.map(f => (
        <div key={f.jugador_id} style={{ ...FILA_BALANCE, opacity: f.visitas < VISITAS_MIN ? 0.5 : 1 }}
          title={`${f.visitas} visitas a la mesa`}>
          <Nombre jugador={f.jugador} i={f.i} />
          <Lado valor={f.encaja} max={max} color={DEJA} izquierda />
          <Lado valor={f.ataque} max={max} color="var(--accent)" />
          <span style={{ ...num, fontSize: 14, fontWeight: 800, textAlign: 'right', color: colorSigno(f.balance, f.margen) }}>
            {signo(f.balance)}
          </span>
        </div>
      ))}
    </div>
  )
}

const FILA_CAMARA = { display: 'grid', gridTemplateColumns: 'minmax(64px, 1.6fr) repeat(5, minmax(0, 1fr))', columnGap: 6, alignItems: 'center' }

function Celda({ valor, sub, color }) {
  return (
    <span style={{ ...num, display: 'flex', flexDirection: 'column', alignItems: 'flex-end', lineHeight: 1.25 }}>
      <span style={{ fontSize: 13, fontWeight: 700, color }}>{valor}</span>
      <span style={{ fontSize: 10, color: 'var(--text-dim)', whiteSpace: 'nowrap' }}>{sub}</span>
    </span>
  )
}

function Punteria({ filas }) {
  return (
    <div style={{ display: 'grid', rowGap: 8 }}>
      <div style={{ ...FILA_CAMARA, ...cabecera, textAlign: 'right' }}>
        <span />
        <span>Mete</span><span>Fácil</span><span>Medio</span><span>Difícil</span><span>Deja</span>
      </div>
      {filas.map(({ jugador_id, jugador, i, camara: c }) => {
        return (
          <div key={jugador_id} style={FILA_CAMARA}>
            <Nombre jugador={jugador} i={i} />
            <Celda valor={porciento(c.mete)} sub={`esp. ${porciento(c.esperado)}`}
              color={colorSigno(c.mete - c.esperado, c.margen)} />
            {c.tramos.map(([metidos, total], k) => (
              <Celda key={k} valor={total ? porciento(metidos / total) : '—'} sub={`${metidos}/${total}`} />
            ))}
            <Celda valor={c.deja == null ? '—' : porciento(c.deja)} sub={`${c.dejados} veces`} />
          </div>
        )
      })}
    </div>
  )
}

const FILA_BANDAS = { display: 'grid', gridTemplateColumns: 'minmax(64px, 1.6fr) repeat(3, minmax(0, 1fr))', columnGap: 6, alignItems: 'center' }

function Bandas({ filas }) {
  return (
    <div style={{ display: 'grid', rowGap: 8 }}>
      <div style={{ ...FILA_BANDAS, ...cabecera, textAlign: 'right' }}>
        <span /><span>Blanca</span><span>Y mete</span><span>Bola</span>
      </div>
      {filas.map(({ jugador_id, jugador, i, bandas: b }) => (
        <div key={jugador_id} style={FILA_BANDAS}>
          <Nombre jugador={jugador} i={i} />
          <Celda valor={b.blanca} sub={b.blanca === 1 ? 'tiro' : 'tiros'} />
          <Celda valor={b.blanca ? porciento(b.blanca_mete / b.blanca) : '—'} sub={`${b.blanca_mete}/${b.blanca}`} />
          <Celda valor={b.bola} sub={`de ${b.seguidas} metidas`} />
        </div>
      ))}
    </div>
  )
}

function Destacado({ emoji, titulo, record, jugador, detalle, numero, onVer }) {
  return (
    <button className="hoverable" onClick={() => onVer(record)} style={{
      background: 'var(--surface2)', borderRadius: 10, padding: '8px 10px', border: 'none', cursor: 'pointer',
      font: 'inherit', color: 'inherit', textAlign: 'left', display: 'flex', alignItems: 'center', gap: 8, minWidth: 0,
    }}>
      <span style={{ fontSize: 20 }}>{emoji}</span>
      <span style={{ minWidth: 0, flex: 1 }}>
        <span style={{ ...cabecera, display: 'block' }}>{titulo}</span>
        <span style={{ fontSize: 13, fontWeight: 700 }}>{jugador.nombre}</span>
        <span style={{ fontSize: 11, color: 'var(--text-dim)' }}> #{numero} · turno {record.turno} · {detalle}</span>
      </span>
      <span style={{ fontSize: 12, color: 'var(--accent)', flexShrink: 0 }}>▶</span>
    </button>
  )
}

// Ataque y defensa en la misma unidad: bolas por visita a la mesa. Así no sale peor quien
// prefiere defender. `juego` es la respuesta de /jugadores/juego.
export default function AtaqueDefensa({ juego, jugadores, numeroPartida, onVerTiro }) {
  const porId = new Map(jugadores.map((j, i) => [j.id, { jugador: j, i }]))
  const filas = juego.jugadores
    .filter(f => porId.has(f.jugador_id))
    .map(f => ({ ...f, ...porId.get(f.jugador_id) }))
  const conBalance = filas.filter(f => f.balance != null)
    .sort((a, b) => (b.visitas >= VISITAS_MIN) - (a.visitas >= VISITAS_MIN) || b.balance - a.balance)
  const conCamara = filas.filter(f => f.camara)
    .sort((a, b) => (b.camara.mete - b.camara.esperado) - (a.camara.mete - a.camara.esperado))
  const conBandas = filas.filter(f => f.bandas)
    .sort((a, b) => (b.bandas.blanca_mete + b.bandas.bola) - (a.bandas.blanca_mete + a.bandas.bola) || b.bandas.blanca - a.bandas.blanca)
  if (!conBalance.length) return null

  const destacados = [
    juego.tiro_dificil && { emoji: '🎯', titulo: 'Tiro más difícil metido', record: juego.tiro_dificil,
      detalle: `entra el ${porciento(juego.tiro_dificil.prob)}` },
    juego.mejor_defensa && { emoji: '🛡️', titulo: 'Mejor defensa', record: juego.mejor_defensa,
      detalle: `dejó un tiro del ${porciento(juego.mejor_defensa.prob)}` },
  ].filter(d => d && porId.has(d.record.jugador_id))

  return (
    <div className="card" style={{ padding: '12px 14px', display: 'grid', gap: 12 }}>
      <div>
        <p style={{ fontSize: 13, fontWeight: 700 }}>Ataque y defensa</p>
        <p style={nota}>
          Bolas por visita a la mesa: las que mete y las que saca el rival justo después. En color, lo que
          ya no se explica por suerte.
        </p>
      </div>
      <Balance filas={conBalance} />

      {conCamara.length > 0 && (
        <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12, display: 'grid', gap: 12 }}>
          <div>
            <p style={{ fontSize: 13, fontWeight: 700 }}>
              Puntería <span style={{ fontWeight: 400, color: 'var(--text-dim)' }}>
                · {conCamara.reduce((s, f) => s + f.camara.tiros, 0)} tiros grabados
              </span>
            </p>
            <p style={nota}>
              «esp.»: lo que saca el grupo desde esas mismas posiciones. «Deja»: opciones que le quedan al
              rival; menos es mejor.
            </p>
          </div>
          <Punteria filas={conCamara} />
          {destacados.length > 0 && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))', gap: 8 }}>
              {destacados.map(d => (
                <Destacado key={d.titulo} {...d} jugador={porId.get(d.record.jugador_id).jugador}
                  numero={numeroPartida(d.record.partida_id)} onVer={onVerTiro} />
              ))}
            </div>
          )}
        </div>
      )}

      {conBandas.length > 0 && (
        <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12, display: 'grid', gap: 12 }}>
          <div>
            <p style={{ fontSize: 13, fontWeight: 700 }}>A banda</p>
            <p style={nota}>
              «Blanca»: da en banda antes de tocar bola. «Bola»: metidas que dan en banda antes de entrar.
            </p>
          </div>
          <Bandas filas={conBandas} />
        </div>
      )}
    </div>
  )
}
