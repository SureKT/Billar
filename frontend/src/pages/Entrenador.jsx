import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { useApi } from '../hooks/useApi'
import { useSessionState } from '../hooks/useSessionState'
import Chip from '../components/Chip'
import MesaPool from '../components/MesaPool'
import { BolaPool } from '../components/Bola'
import { fechaCorta } from '../components/stats/StatPrimitives'
import { showToast } from '../utils/toast'

const ESTADOS = {
  flojo:  { texto: 'Flojo',  color: '#f87171' },
  fuerte: { texto: 'Fuerte', color: '#4ade80' },
}
const ULTIMOS = 6      // resultados del reto que se enseñan

const num = { fontVariantNumeric: 'tabular-nums' }
const dim = { fontSize: 11, color: 'var(--text-dim)', lineHeight: 1.45 }
// La defensa va en bolas; el resto son porcentajes
const formato = (area, v) => (area === 'defensa' ? v.toFixed(2) : `${Math.round(v * 100)}%`)

function Mesa({ ancho, ...props }) {
  return (
    <div style={{ position: 'relative', width: ancho, aspectRatio: '9 / 16', flexShrink: 0, borderRadius: 8, overflow: 'hidden' }}>
      <MesaPool {...props} />
    </div>
  )
}

function Reto({ jugadorId, area, reto, onCambio }) {
  const [aciertos, setAciertos] = useState(Math.min(reto.meta, reto.intentos))
  const [guardando, setGuardando] = useState(false)
  const ultimos = reto.resultados.slice(-ULTIMOS)

  async function hacer(accion) {
    setGuardando(true)
    try { await accion(); await onCambio() }
    catch (e) { showToast(e.message) }
    finally { setGuardando(false) }
  }

  function apuntar() {
    const superado = aciertos >= reto.meta
    hacer(async () => {
      await api.apuntarReto(jugadorId, area, aciertos)
      showToast(superado ? '🎯 Reto superado' : 'Resultado apuntado', 'success')
    })
  }

  const paso = (d, texto, etiqueta) => (
    <button className="btn" onClick={() => setAciertos(a => a + d)} aria-label={etiqueta}
      disabled={aciertos + d < 0 || aciertos + d > reto.intentos}
      style={{ width: 40, height: 40, padding: 0, fontSize: 18 }}>{texto}</button>
  )

  return (
    <div style={{ display: 'flex', gap: 12, padding: '4px 12px 12px' }}>
      {Object.keys(reto.bolas).length > 0 && <Mesa ancho={118} bolas={reto.bolas} linea={reto.linea} tamano={14} />}
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 8 }}>
        <div>
          <p style={{ fontSize: 14, fontWeight: 700 }}>{reto.nombre}</p>
          <p style={{ fontSize: 12, lineHeight: 1.45 }}>{reto.como}</p>
          <p style={{ ...dim, marginTop: 2 }}>Vale si {reto.acierto}.</p>
        </div>
        <p style={{ ...num, fontSize: 13, fontWeight: 700, color: 'var(--accent)' }}>
          {reto.dominado ? '🏆 Dominado' : `Meta: ${reto.meta} de ${reto.intentos}`}
        </p>
        {ultimos.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center' }}>
            {ultimos.map(r => (
              <span key={r.id} title={fechaCorta(r.fecha)} style={{
                ...num, fontSize: 11, fontWeight: 700, padding: '2px 6px', borderRadius: 4, background: 'var(--surface2)',
              }}>{r.aciertos}/{r.intentos}</span>
            ))}
            <button onClick={() => hacer(() => api.borrarResultadoReto(ultimos.at(-1).id))} disabled={guardando}
              style={{ background: 'none', color: 'var(--text-dim)', fontSize: 11, padding: '6px 4px' }}>↩ Deshacer</button>
          </div>
        )}
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6, marginTop: 'auto' }}>
          {paso(-1, '−', 'Un acierto menos')}
          <span aria-live="polite" style={{ ...num, minWidth: 24, textAlign: 'center', fontSize: 18, fontWeight: 800 }}>{aciertos}</span>
          {paso(1, '＋', 'Un acierto más')}
          <button className="btn btn-primary" onClick={apuntar} disabled={guardando}
            style={{ flex: 1, height: 40, padding: '0 10px', fontSize: 13 }}>Apuntar</button>
        </div>
      </div>
    </div>
  )
}

function FilaArea({ a, abierta, onAbrir, jugadorId, onCambio }) {
  const estado = ESTADOS[a.estado]
  return (
    <div style={{ borderTop: '1px solid var(--border)' }}>
      <button onClick={onAbrir} aria-expanded={abierta} style={{
        width: '100%', display: 'flex', alignItems: 'center', gap: 10, padding: '10px 12px',
        background: 'none', color: 'var(--text)', textAlign: 'left',
      }}>
        <span style={{ flex: 1, minWidth: 0 }}>
          <span style={{ fontSize: 13, fontWeight: 700 }}>
            {a.camara && '📷 '}{a.nombre}
            {estado && <span style={{ marginLeft: 6, fontSize: 11, color: estado.color }}>{estado.texto}</span>}
          </span>
          {a.estado && <span style={{ ...dim, display: 'block' }}>{a.dato} · {a.veces} veces</span>}
        </span>
        {a.estado && (
          <span style={{ ...num, textAlign: 'right', lineHeight: 1.25, flexShrink: 0 }}>
            <span style={{ display: 'block', fontSize: 15, fontWeight: 800, color: estado?.color }}>{formato(a.area, a.valor)}</span>
            <span style={{ fontSize: 10, color: 'var(--text-dim)' }}>
              {a.camara || a.area === 'defensa' ? 'esp.' : 'grupo'} {formato(a.area, a.grupo)}
            </span>
          </span>
        )}
        <span style={{ fontSize: 10, color: 'var(--text-dim)' }}>{abierta ? '▲' : '▼'}</span>
      </button>
      {abierta && <Reto jugadorId={jugadorId} area={a.area} reto={a.reto} onCambio={onCambio} />}
    </div>
  )
}

function Plan({ jugadorId, datos, onCambio }) {
  const navigate = useNavigate()
  const { areas, repetir, tiros, partidas } = datos
  const [abierta, setAbierta] = useState(areas[0].area)
  const medidas = areas.filter(a => a.estado), sinDatos = areas.filter(a => !a.estado)
  const flojas = areas.filter(a => a.estado === 'flojo')

  const fila = a => (
    <FilaArea key={a.area} a={a} jugadorId={jugadorId} onCambio={onCambio}
      abierta={abierta === a.area} onAbrir={() => setAbierta(v => (v === a.area ? null : a.area))} />
  )

  return (
    <>
      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        <div style={{ padding: '10px 12px' }}>
          <p style={{ fontSize: 14, fontWeight: 700 }}>
            {!areas[0].estado ? 'Faltan partidas para saber el punto débil'
              : flojas.length ? `Punto débil: ${flojas[0].nombre.toLowerCase()}`
                : 'Sin punto débil claro'}
          </p>
          <p style={dim}>
            {partidas} {partidas === 1 ? 'partida' : 'partidas'} · {tiros
              ? `${tiros} tiros grabados`
              : 'sin tiros grabados: con cámara saldrán también cortes y distancias'}.
            {areas[0].estado && ' De más flojo a más fuerte; en color, lo que ya no se explica por suerte.'}
          </p>
        </div>
        {medidas.map(fila)}
        {sinDatos.length > 0 && medidas.length > 0 && (
          <p style={{ ...dim, borderTop: '1px solid var(--border)', padding: '10px 12px 6px' }}>Más retos, aún sin datos para comparar</p>
        )}
        {sinDatos.map(fila)}
      </div>

      {repetir.length > 0 && (
        <div className="card" style={{ padding: '10px 12px 12px', display: 'grid', gap: 10 }}>
          <div>
            <p style={{ fontSize: 14, fontWeight: 700 }}>Repite estos fallos</p>
            <p style={dim}>Tus tiros fallados que más suelen entrar. Coloca las bolas igual y vuelve a probar.</p>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 150px))', gap: 8 }}>
            {repetir.map(t => (
              <button key={t.tiro_id} className="hoverable"
                onClick={() => navigate(`/partida/${t.partida_id}/video?tiro=${t.tiro_id}`)}
                aria-label={`Ver el vídeo del fallo con la ${t.bola}`}
                style={{ background: 'var(--surface2)', borderRadius: 8, padding: '0 0 8px', color: 'var(--text)', minWidth: 0 }}>
                <Mesa ancho="100%" bolas={t.bolas} />
                <span style={{ ...num, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 5, fontSize: 12, fontWeight: 700 }}>
                  <span style={{ display: 'flex', pointerEvents: 'none' }}><BolaPool numero={t.bola} size={18} /></span>
                  {Math.round(t.prob * 100)}% <span style={{ color: 'var(--accent)' }}>▶</span>
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </>
  )
}

function PlanDe({ jugadorId }) {
  const { data, error, reload } = useApi(() => api.getEntrenador(jugadorId), [jugadorId])
  if (error && !data) return <p className="empty">{error}</p>
  if (!data) return <div className="spinner" />
  return <Plan jugadorId={jugadorId} datos={data} onCambio={reload} />
}

export default function Entrenador() {
  const navigate = useNavigate()
  const { id } = useParams()
  const { data: jugadores } = useApi(api.getJugadores)
  const [ultimo, setUltimo] = useSessionState('entrenador_jugador', null)
  const activos = (jugadores ?? []).filter(j => j.activo || j.id === Number(id))
  const elegido = id ? Number(id) : (activos.find(j => j.id === ultimo) ?? activos[0])?.id

  function elegir(j) {
    setUltimo(j.id)
    navigate(`/entrenador/${j.id}`, { replace: true })   // Volver sale de la página, no recorre jugadores
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--gap)', maxWidth: 760, margin: '0 auto', width: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <button onClick={() => navigate(-1)} title="Volver" aria-label="Volver"
          style={{ background: 'none', padding: '4px 6px', color: 'var(--text-dim)', fontSize: 20, lineHeight: 1 }}>‹</button>
        <h2 style={{ fontSize: 20 }}>Entrenador</h2>
      </div>
      <div style={{
        position: 'sticky', top: 'var(--nav-height)', zIndex: 50, background: 'var(--bg)',
        padding: '6px 16px', margin: '0 -16px', display: 'flex', gap: 6, flexWrap: 'wrap',
      }}>
        {activos.map(j => <Chip key={j.id} label={j.nombre} activo={j.id === elegido} onClick={() => elegir(j)} />)}
      </div>
      {jugadores?.length === 0 && <p className="empty">Sin jugadores</p>}
      {/* key: al cambiar de jugador no quedan abiertos ni a medias los retos del anterior */}
      {elegido && <PlanDe key={elegido} jugadorId={elegido} />}
    </div>
  )
}
