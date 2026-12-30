import { useState, useRef, useEffect, useMemo } from 'react'
import { useParams, useNavigate, useSearchParams } from 'react-router-dom'
import { usePartidaData } from '../hooks/usePartidaData'
import { BolaPool } from '../components/Bola'
import { camaraDifiere, CamaraVio } from '../components/partida/ClipTiro'
import { nombresFaltas } from '../utils/faltas'
import { api } from '../api/client'
import { compartirArchivo } from '../utils/compartir'
import { signoAura, colorAura } from '../utils/aura'

const TEAM_COLOR = { 1: 'var(--team1)', 2: 'var(--team2)' }
const VELOCIDADES = [1, 2, 0.5]
const ETIQUETA_VEL = { 1: '1×', 2: '2×', 0.5: '½×' }

function Boton({ onClick, title, children, disabled, principal }) {
  return (
    <button
      className={`btn ${principal ? 'btn-primary' : 'btn-ghost'}`} onClick={onClick}
      title={title} aria-label={title} disabled={disabled}
      style={{ flex: principal ? 1.4 : 1, minWidth: 0, padding: '9px 4px', fontSize: 14, opacity: disabled ? 0.35 : 1 }}
    >{children}</button>
  )
}

function Icono({ d }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d={d} /></svg>
}

// La partida entera sin las esperas: los clips de los tiros, uno detrás de otro.
export default function VerPartida() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { partida, turnos, tiros, jugadores, faltas, loading } = usePartidaData(id)

  const escenas = useMemo(() => tiros.filter(t => t.clip).map(tiro => {
    const turno = turnos.find(t => t.id === tiro.turno_id) ?? null
    const equipo = !turno ? null : partida?.equipo1_jugadores.includes(turno.jugador_id) ? 1 : 2
    return {
      tiro, turno,
      color: TEAM_COLOR[equipo] ?? 'var(--text-dim)',
      jugador: jugadores.find(j => j.id === turno?.jugador_id)?.nombre ?? 'Sin turno',
      bolas: turno ? (turno.bolas_metidas ?? []) : tiro.metidas,
      falta: nombresFaltas(turno, faltas).join(' + ') || null,
    }
  }), [tiros, turnos, jugadores, faltas, partida])

  const [elegido, setActual]      = useState(null)
  const [avance, setAvance]       = useState(0)      // 0-1 dentro del tiro actual
  const [parado, setParado]       = useState(false)
  const [velocidad, setVelocidad] = useState(1)
  const [visible, setVisible]     = useState(null)   // tiro cuya imagen se ve
  const [aura, setAura]           = useState({})     // id de tiro → puntos
  const [compartiendo, setCompartiendo] = useState(null)   // null | 'preparando' | 'error'
  const videosRef = useRef({})                       // id de tiro → <video>

  // Se puede abrir en un tiro concreto: ?tiro=id
  const pedido = escenas.findIndex(e => e.tiro.id === Number(params.get('tiro')))
  const actual = elegido ?? Math.max(0, pedido)
  const escena = escenas[Math.min(actual, escenas.length - 1)]
  const siguiente = escenas[actual + 1]
  const tiroId = escena?.tiro.id
  const video = () => videosRef.current[tiroId]

  // Cada tiro tiene su propio <video>, uno encima de otro: el anterior sigue a la vista en su
  // último fotograma hasta que el nuevo tiene imagen. Cambiar el src de uno solo daba un
  // parpadeo en negro. El siguiente ya está debajo, cargado.
  const enPantalla = escenas.filter(e => [visible, tiroId, siguiente?.tiro.id].includes(e.tiro.id))

  useEffect(() => {
    const v = video()
    if (!v) return
    Object.values(videosRef.current).forEach(o => { if (o && o !== v) o.pause() })
    let vigente = true
    const mostrar = () => { if (vigente) setVisible(tiroId) }
    if (v.currentTime > 0) v.currentTime = 0
    v.requestVideoFrameCallback?.(mostrar)
    v.addEventListener('timeupdate', mostrar)     // por si el navegador no tiene lo anterior
    v.play().catch(() => {})
    return () => { vigente = false; v.removeEventListener('timeupdate', mostrar) }
  }, [tiroId, loading])   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (video()) video().playbackRate = velocidad
  }, [velocidad, tiroId, loading])   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    api.getAuraPartida(id)
      .then(d => setAura(Object.fromEntries((d ?? []).filter(a => a.tiro_id).map(a => [a.tiro_id, a.puntos]))))
      .catch(() => {})
  }, [id])

  useEffect(() => { setCompartiendo(null) }, [tiroId])

  async function compartir() {
    const { tiro, jugador, bolas } = escena
    const puntos = aura[tiro.id]
    const texto = [jugador, bolas.length ? `bola ${bolas.join(', ')}` : null, puntos ? `✨ ${signoAura(puntos)} de aura` : null]
      .filter(Boolean).join(' · ')
    setCompartiendo('preparando')
    try {
      const res = await fetch(tiro.clip)
      if (!res.ok) throw new Error(res.statusText)
      await compartirArchivo(new Blob([await res.blob()], { type: 'video/mp4' }), `billar-${partida.numero ?? id}-tiro-${actual + 1}.mp4`, texto)
      setCompartiendo(null)
    } catch {
      setCompartiendo('error')
    }
  }

  function ir(i) {
    if (i < 0 || i >= escenas.length) return
    setAvance(0)
    if (i === actual) {
      video().currentTime = 0
      video().play().catch(() => {})
    } else setActual(i)
  }

  function alternar() {
    const v = video()
    if (!v) return
    if (v.ended && actual === escenas.length - 1) { ir(0); return }
    if (v.paused) v.play().catch(() => {}); else v.pause()
  }

  // Teclado en desktop: espacio y flechas
  useEffect(() => {
    function onKey(e) {
      if (e.target.closest?.('button, input, a') && e.key === ' ') return
      if (e.key === ' ') { e.preventDefault(); alternar() }
      if (e.key === 'ArrowRight') ir(actual + 1)
      if (e.key === 'ArrowLeft') ir(actual - 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  if (loading) return <div className="spinner" />
  if (!partida) return <p style={{ color: 'var(--team2)' }}>Partida no encontrada</p>

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 560, margin: '0 auto', width: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <button
          onClick={() => navigate(-1)} title="Volver"
          style={{ background: 'none', padding: '4px 6px', color: 'var(--text-dim)', fontSize: 20, lineHeight: 1 }}
        >‹</button>
        <h2 style={{ fontSize: 17, fontWeight: 700, whiteSpace: 'nowrap' }}>
          {partida.modalidad === 'bola8' ? 'Bola 8' : 'Bola 9'}
          <span style={{ color: 'var(--text-dim)', fontWeight: 400 }}> · #{partida.numero ?? id}</span>
        </h2>
        {escena && (
          <span style={{ marginLeft: 'auto', fontSize: 12, color: 'var(--text-dim)', fontVariantNumeric: 'tabular-nums' }}>
            Tiro {actual + 1} de {escenas.length}
          </span>
        )}
      </div>

      {!escena && (
        <p style={{ color: 'var(--text-dim)', fontSize: 14 }}>Esta partida no tiene vídeo: la cámara no estaba grabando.</p>
      )}

      {escena && (
        <>
          <div
            onClick={alternar}
            style={{
              alignSelf: 'center', aspectRatio: '9 / 16', maxWidth: '100%', position: 'relative', overflow: 'hidden',
              height: 'calc(100dvh / var(--zoom, 1) - var(--nav-height) - var(--nav-bottom) - 214px)', minHeight: 300,
              borderRadius: 10, background: '#000', cursor: 'pointer',
            }}
          >
            {enPantalla.map(({ tiro }) => {
              const esActual = tiro.id === tiroId
              return (
                <video
                  key={tiro.id} src={tiro.clip} preload="auto" muted playsInline
                  ref={el => { if (el) videosRef.current[tiro.id] = el; else delete videosRef.current[tiro.id] }}
                  onPlay={() => { if (esActual) setParado(false) }}
                  onPause={e => { if (esActual && !e.target.ended) setParado(true) }}
                  onTimeUpdate={e => { if (esActual) setAvance(e.target.currentTime / (e.target.duration || 1)) }}
                  onEnded={() => { if (!esActual) return; if (siguiente) ir(actual + 1); else setParado(true) }}
                  style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', zIndex: tiro.id === visible ? 1 : 0 }}
                />
              )
            })}
          </div>

          {/* Qué pasa en este tiro */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', minHeight: 26, fontSize: 13 }}>
            <span style={{ fontWeight: 700, color: escena.color }}>
              {escena.turno && <span style={{ color: 'var(--text-dim)', fontWeight: 400 }}>#{escena.turno.numero} </span>}
              {escena.jugador}
            </span>
            {escena.bolas.map(n => <BolaPool key={n} numero={n} size={22} />)}
            {aura[tiroId] && (
              <span style={{ fontWeight: 800, color: colorAura(aura[tiroId]) }}>✨ {signoAura(aura[tiroId])}</span>
            )}
            {escena.falta && (
              <span className="badge" style={{ background: 'rgba(127,29,29,.5)', color: '#fca5a5', fontSize: 11 }}>{escena.falta}</span>
            )}
            {camaraDifiere(escena.tiro, escena.turno) && <CamaraVio tiro={escena.tiro} size={18} />}
            <button
              className="btn btn-ghost" onClick={compartir} disabled={compartiendo === 'preparando'}
              style={{ marginLeft: 'auto', padding: '5px 10px', fontSize: 12, color: compartiendo === 'error' ? '#fca5a5' : undefined }}
            >{compartiendo === 'preparando' ? 'Preparando…' : compartiendo === 'error' ? 'No se pudo · Reintentar' : '↑ Compartir tiro'}</button>
          </div>

          {/* La partida de un vistazo: un tramo por tiro, con sus bolas y faltas encima */}
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 2 }}>
            {escenas.map((e, i) => (
              <button
                key={e.tiro.id} onClick={() => ir(i)}
                title={`${e.turno ? `#${e.turno.numero} ` : ''}${e.jugador}${e.bolas.length ? ` · ${e.bolas.join(', ')}` : ''}${e.falta ? ` · ${e.falta}` : ''}`}
                style={{
                  flex: `${e.tiro.duracion} 1 0`, minWidth: 0, padding: '4px 0', background: 'none',
                  display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 1,
                }}
              >
                {e.falta && <span style={{ fontSize: 9, lineHeight: 1, color: '#fca5a5', fontWeight: 800 }}>F</span>}
                {e.bolas.map(n => (
                  <span key={n} style={{ pointerEvents: 'none', display: 'inline-flex' }}><PuntoBola numero={n} /></span>
                ))}
                <span style={{
                  width: '100%', height: 8, marginTop: 2, borderRadius: 2, overflow: 'hidden', position: 'relative',
                  outline: i === actual ? '1.5px solid var(--text)' : 'none',
                }}>
                  <span style={{ position: 'absolute', inset: 0, background: e.color, opacity: 0.3 }} />
                  <span style={{
                    position: 'absolute', inset: 0, background: e.color, transformOrigin: 'left',
                    transform: `scaleX(${i < actual ? 1 : i === actual ? avance : 0})`,
                  }} />
                </span>
              </button>
            ))}
          </div>

          <div style={{ display: 'flex', gap: 6 }}>
            <Boton onClick={() => ir(actual - 1)} title="Tiro anterior" disabled={actual === 0}><Icono d="M6 5h2.5v14H6zM19 5v14L9.5 12z" /></Boton>
            <Boton onClick={alternar} title={parado ? 'Reproducir' : 'Pausar'} principal>
              <Icono d={parado ? 'M7 4.5v15l12-7.5z' : 'M6.5 5h4v14h-4zM13.5 5h4v14h-4z'} />
            </Boton>
            <Boton onClick={() => ir(actual + 1)} title="Tiro siguiente" disabled={!siguiente}><Icono d="M15.5 5H18v14h-2.5zM5 5v14l9.5-7z" /></Boton>
            <Boton onClick={() => setVelocidad(v => VELOCIDADES[(VELOCIDADES.indexOf(v) + 1) % VELOCIDADES.length])} title="Velocidad">
              {ETIQUETA_VEL[velocidad]}
            </Boton>
            <Boton
              onClick={() => navigate(`/partida/${id}`, { state: { editarTurno: escena.turno.id } })}
              title="Corregir este turno" disabled={!escena.turno}
            >✎</Boton>
          </div>
        </>
      )}
    </div>
  )
}

// Bola diminuta para la barra: a este tamaño el número no se lee, basta color y franja
const COLOR_BOLA = ['#f0f0f0', '#f5c800', '#1a5fa8', '#d62b2b', '#6b2f8a', '#e8620a', '#1a7a3a', '#8b1a1a', '#111']
function PuntoBola({ numero }) {
  const color = COLOR_BOLA[numero > 8 ? numero - 8 : numero]
  return (
    <span style={{
      width: 9, height: 9, borderRadius: '50%', boxShadow: '0 0 0 1px rgba(255,255,255,.35)',
      background: numero > 8 ? `linear-gradient(#f2f2f2 25%, ${color} 25% 75%, #f2f2f2 75%)` : color,
    }} />
  )
}
