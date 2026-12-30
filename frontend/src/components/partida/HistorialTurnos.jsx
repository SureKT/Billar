import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { BolaPool } from '../Bola'
import ClipTiro, { camaraDifiere } from './ClipTiro'
import SelectorFaltas from './SelectorFaltas'
import { api } from '../../api/client'
import FaltaRapida from './FaltaRapida'
import PreguntaReasignar from './PreguntaReasignar'
import { bolasCaidas, faltasApuntadas, nombresFaltas } from '../../utils/faltas'

const TEAM_COLOR = {
  1: 'var(--team1)',
  2: 'var(--team2)',
}

function InsertarTurno({ despuesDe, partida, jugadores, equipo1Jugadores, equipo2Jugadores, faltas, onGuardar, onCancelar }) {
  const jugadoresPartida = jugadores.filter(j =>
    equipo1Jugadores.includes(j.id) || equipo2Jugadores.includes(j.id)
  )
  const [jugadorId, setJugadorId] = useState(jugadoresPartida[0]?.id ?? null)
  const [bolas, setBolas] = useState([])
  const [faltasIds, setFaltasIds] = useState([])
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState(null)

  const esBola9 = partida?.modalidad === 'bola9'
  const bolaIds = esBola9
    ? [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    : [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
  function toggleBola(n) {
    setBolas(prev => prev.includes(n) ? prev.filter(x => x !== n) : [...prev, n])
  }

  async function guardar() {
    if (!jugadorId) return
    setGuardando(true); setError(null)
    try {
      await onGuardar({ despues_de_numero: despuesDe, jugador_id: jugadorId, bolas_metidas: bolas, falta_ids: faltasIds })
    } catch (e) {
      setError(e.message)
      setGuardando(false)
    }
  }

  return (
    <div style={{
      padding: '12px', borderRadius: 8, margin: '2px 0',
      background: 'var(--surface2)', border: '1px dashed var(--accent)',
      display: 'flex', flexDirection: 'column', gap: 10,
    }}>
      <p style={{ fontSize: '11px', fontWeight: 700, color: 'var(--accent)', textTransform: 'uppercase', letterSpacing: '.04em', margin: 0 }}>
        ＋ Insertar turno entre #{despuesDe} y #{despuesDe + 1}
      </p>

      {/* Jugador */}
      <div>
        <p style={{ fontSize: '11px', color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em', marginBottom: 6 }}>Jugador</p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
          {jugadoresPartida.map(j => {
            const esEq1 = equipo1Jugadores.includes(j.id)
            const col = TEAM_COLOR[esEq1 ? 1 : 2]
            const sel = jugadorId === j.id
            return (
              <button key={j.id} onClick={() => setJugadorId(j.id)} style={{
                padding: '5px 12px', borderRadius: 8, fontSize: '13px', fontWeight: 600,
                border: sel ? `1.5px solid ${col}` : '1px solid var(--border)',
                background: sel ? `${col}22` : 'var(--surface)',
                color: sel ? col : 'var(--text-dim)', cursor: 'pointer',
              }}>{j.nombre}</button>
            )
          })}
        </div>
      </div>

      {/* Bolas */}
      <div>
        <p style={{ fontSize: '11px', color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em', marginBottom: 6 }}>Bolas metidas</p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {bolaIds.map(n => (
            <BolaPool key={n} numero={n} size={30} seleccionada={bolas.includes(n)} onClick={() => toggleBola(n)} />
          ))}
        </div>
      </div>

      <SelectorFaltas faltas={faltas} seleccionadas={faltasIds} onChange={setFaltasIds} />

      {error && <p style={{ fontSize: '12px', color: '#fca5a5', margin: 0 }}>⚠ {error}</p>}

      <div style={{ display: 'flex', gap: 8 }}>
        <button className="btn btn-primary" onClick={guardar} disabled={guardando || !jugadorId}
          style={{ flex: 1, padding: '8px', fontSize: '13px' }}>
          {guardando ? '…' : '＋ Insertar'}
        </button>
        <button className="btn btn-ghost" onClick={onCancelar} disabled={guardando}
          style={{ padding: '8px 14px', fontSize: '13px' }}>
          Cancelar
        </button>
      </div>
    </div>
  )
}

function EditorTurno({ turno, faltas, partida, jugadores, equipo1Jugadores, equipo2Jugadores, onGuardar, onCancelar }) {
  const [jugadorId, setJugadorId] = useState(turno.jugador_id)
  const [bolas, setBolas] = useState(() => bolasCaidas(turno))
  const [faltasIds, setFaltasIds] = useState(() => faltasApuntadas(turno, faltas))
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState(null)

  const jugadoresPartida = (jugadores ?? []).filter(j =>
    (equipo1Jugadores ?? []).includes(j.id) || (equipo2Jugadores ?? []).includes(j.id)
  )
  const esBola9 = partida?.modalidad === 'bola9'
  const bolaIds = esBola9
    ? [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    : [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]

  function toggleBola(n) {
    setBolas(prev =>
      prev.includes(n) ? prev.filter(x => x !== n) : [...prev, n]
    )
  }

  async function guardar() {
    setGuardando(true)
    setError(null)
    try {
      await onGuardar(turno.id, { jugador_id: jugadorId, bolas_metidas: bolas, falta_ids: faltasIds })
    } catch (e) {
      setError(e.message)
      setGuardando(false)
    }
  }

  return (
    <div style={{
      marginTop: 10, padding: '12px', borderRadius: 8,
      background: 'var(--surface2)', border: '1px solid var(--border)',
      display: 'flex', flexDirection: 'column', gap: 10,
    }}>

      {/* Selector de jugador */}
      {jugadoresPartida.length > 1 && (
        <div>
          <p style={{ fontSize: '11px', color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em', marginBottom: 6 }}>Jugador</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
            {jugadoresPartida.map(j => {
              const esEq1 = (equipo1Jugadores ?? []).includes(j.id)
              const col = TEAM_COLOR[esEq1 ? 1 : 2]
              const sel = jugadorId === j.id
              return (
                <button key={j.id} onClick={() => setJugadorId(j.id)} style={{
                  padding: '5px 12px', borderRadius: 8, fontSize: '13px', fontWeight: 600,
                  border: sel ? `1.5px solid ${col}` : '1px solid var(--border)',
                  background: sel ? `${col}22` : 'var(--surface)',
                  color: sel ? col : 'var(--text-dim)', cursor: 'pointer',
                }}>{j.nombre}</button>
              )
            })}
          </div>
        </div>
      )}

      {/* Selector de bolas */}
      <div>
        <p style={{ fontSize: '11px', color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em', marginBottom: 6 }}>
          Bolas metidas
        </p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {bolaIds.map(n => (
            <BolaPool
              key={n}
              numero={n}
              size={30}
              seleccionada={bolas.includes(n)}
              onClick={() => toggleBola(n)}
            />
          ))}
        </div>
      </div>

      <SelectorFaltas faltas={faltas} seleccionadas={faltasIds} onChange={setFaltasIds} />

      {error && <p style={{ fontSize: '12px', color: '#fca5a5', margin: 0 }}>⚠ {error}</p>}

      <div style={{ display: 'flex', gap: 8 }}>
        <button
          className="btn btn-primary"
          onClick={guardar}
          disabled={guardando}
          style={{ flex: 1, padding: '8px', fontSize: '13px' }}
        >
          {guardando ? '…' : '✓ Guardar'}
        </button>
        <button
          className="btn btn-ghost"
          onClick={onCancelar}
          disabled={guardando}
          style={{ padding: '8px 14px', fontSize: '13px' }}
        >
          Cancelar
        </button>
      </div>
    </div>
  )
}

export default function HistorialTurnos({
  turnos, tiros = [], jugadores, faltas,
  equipo1Jugadores, equipo2Jugadores,
  partida, onReload, modoEdicion = false, onEntrarEdicion, onSalirEdicion,
  abiertoInicial = false, editarInicial = null, automatico = false, faltaRapida = false,
}) {
  const [mostrar, setMostrar] = useState(abiertoInicial || editarInicial !== null)
  const navigate = useNavigate()
  const [editandoId, setEditandoId] = useState(editarInicial)
  const [videoId, setVideoId] = useState(null)
  const editorRef = useRef(null)
  const [insertandoDespuesDe, setInsertandoDespuesDe] = useState(null)
  const [confirmarEliminarId, setConfirmarEliminarId] = useState(null)
  const [faltaId, setFaltaId] = useState(null)        // turno con las faltas rápidas abiertas
  const [propuesta, setPropuesta] = useState(null)    // turnos que cambiarían de jugador
  const corregible = modoEdicion && !propuesta        // primero se responde a la pregunta

  // Al entrar en modo edición, abrir el historial: editar a ciegas (colapsado) confunde
  useEffect(() => { if (modoEdicion) setMostrar(true) }, [modoEdicion])

  // Con la cámara apuntando, el historial es donde se ve lo que va anotando
  useEffect(() => { if (automatico) setMostrar(true) }, [automatico])

  // Cerrar editores abiertos si se desactiva el modo edición
  if (!modoEdicion && (editandoId !== null || insertandoDespuesDe !== null || confirmarEliminarId !== null)) {
    setEditandoId(null)
    setInsertandoDespuesDe(null)
    setConfirmarEliminarId(null)
  }

  // Al llegar desde el vídeo, llevar la vista al turno que se va a corregir
  useEffect(() => {
    if (editarInicial !== null) editorRef.current?.scrollIntoView({ block: 'start' })
  }, [editarInicial])

  const conVideo = tiros.filter(t => t.clip)
  const tiroDe = Object.fromEntries(conVideo.filter(t => t.turno_id).map(t => [t.turno_id, t]))
  const segVideo = Math.round(conVideo.reduce((s, t) => s + t.duracion, 0))

  async function handleGuardar(turnoId, datos) {
    const r = await api.editarTurno(partida.id, turnoId, datos)
    setPropuesta(r.reasignar)
    setEditandoId(null)
    setFaltaId(null)
    onReload?.()
  }

  async function handleEliminar(turnoId) {
    const r = await api.eliminarTurno(partida.id, turnoId)
    setPropuesta(r.reasignar)
    setEditandoId(null)
    onReload?.()
  }

  async function handleInsertar(datos) {
    const r = await api.insertarTurno(partida.id, datos)
    setPropuesta(r.reasignar)
    setInsertandoDespuesDe(null)
    onReload?.()
  }

  async function handleReasignar(desde) {
    await api.reasignarTurnos(partida.id, desde.turno_id, desde.jugador_id)
    setPropuesta(null)
    onReload?.()
  }

  return (
    <div>
      <div style={{ display: 'flex', gap: 8, marginBottom: mostrar ? 8 : 0 }}>
        <button className="btn btn-ghost" style={{ flex: 1 }} onClick={() => setMostrar(v => !v)}>
          {mostrar ? '▲ Ocultar historial' : `▼ Historial (${turnos.length} turnos)`}
        </button>
        {conVideo.length > 0 && (
          <button
            className="btn btn-ghost" style={{ flexShrink: 0, color: 'var(--accent)' }}
            onClick={() => navigate(`/partida/${partida.id}/video`)}
            title="Ver la partida en vídeo, sin las esperas"
          >▶ Vídeo {Math.floor(segVideo / 60)}:{String(segVideo % 60).padStart(2, '0')}</button>
        )}
      </div>

      {mostrar && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {propuesta && (
            <div style={{ position: 'sticky', top: 'var(--nav-height)', zIndex: 10 }}>
              <PreguntaReasignar
                propuesta={propuesta} partida={partida} jugadores={jugadores}
                onReasignar={handleReasignar} onDejar={() => setPropuesta(null)}
              />
            </div>
          )}
          {corregible && (
            <div style={{
              position: 'sticky', top: 'var(--nav-height)', zIndex: 10,
              display: 'flex', alignItems: 'center', gap: 8,
              padding: '8px 12px', borderRadius: 8,
              background: 'linear-gradient(var(--accent-bg), var(--accent-bg)), var(--bg)',   // opaca: pasan turnos por debajo
              border: '1px solid var(--accent)',
            }}>
              <span style={{ flex: 1, fontSize: 12, fontWeight: 700, color: 'var(--accent)', textTransform: 'uppercase', letterSpacing: '.04em' }}>
                ✎ Editando turnos
              </span>
              <button onClick={onSalirEdicion} className="btn btn-primary" style={{ padding: '5px 14px', fontSize: 13 }}>
                ✓ Terminar
              </button>
            </div>
          )}
          {(() => {
            // Pre-calcular racha de faltas por equipo en cada turno
            const ordenados = [...turnos].sort((a, b) => a.numero - b.numero)
            const rachaFaltas = {}
            for (const t of ordenados) {
              const equipoIds = equipo1Jugadores.includes(t.jugador_id) ? equipo1Jugadores : equipo2Jugadores
              const turnosEquipo = ordenados.filter(x => equipoIds.includes(x.jugador_id) && x.numero <= t.numero)
              let streak = 0
              for (let i = turnosEquipo.length - 1; i >= 0; i--) {
                if (turnosEquipo[i].falta_id) streak++
                else break
              }
              rachaFaltas[t.id] = streak
            }
            return [...turnos].reverse().map((t, idx, arr) => {
            const esEq1 = equipo1Jugadores.includes(t.jugador_id)
            const tColor = TEAM_COLOR[esEq1 ? 1 : 2]
            const jNombre = jugadores.find(j => j.id === t.jugador_id)?.nombre ?? `#${t.jugador_id}`
            const editando = editandoId === t.id
            const tiro = tiroDe[t.id]
            const viendo = !!tiro && (videoId === t.id || editando)   // al corregir, el vídeo delante
            const conFaltaRapida = faltaRapida && idx === arr.findIndex(x => !x.anulado) && !modoEdicion && !propuesta
            const poniendoFalta = conFaltaRapida && faltaId === t.id
            // En la lista invertida, arr[idx+1] es el turno cronológicamente anterior (mostrado debajo)
            const turnoAnteriorCronologico = arr[idx + 1]
            const insertandoAqui = insertandoDespuesDe === turnoAnteriorCronologico?.numero

            const turnoCard = (
              <div className="card" ref={editando ? editorRef : null} style={{
                padding: '10px 14px', fontSize: '13px',
                borderLeft: `3px solid ${tColor}`,
                opacity: t.anulado && !editando ? 0.5 : 1,
                scrollMarginTop: 'calc(var(--nav-height) + 56px)',   // bajo la barra de edición
                // Historiales largos (40+ turnos): el navegador omite el render
                // de las filas fuera de viewport. contain-intrinsic-size reserva
                // el alto para que el scrollbar no salte.
                contentVisibility: 'auto',
                containIntrinsicSize: 'auto 48px',
              }}>
                <div style={{
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  marginBottom: (t.bolas_metidas?.length ?? 0) > 0 && !editando ? 8 : 0,
                }}>
                  <span style={{ fontWeight: 700, color: tColor, whiteSpace: 'nowrap', marginRight: 8 }}>
                    <span style={{ color: 'var(--text-dim)', fontWeight: 400 }}>#{t.numero} </span>
                    {jNombre}
                  </span>
                  <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'flex-end', gap: 4, alignItems: 'center' }}>
                    {t.anulado && (
                      <span className="badge" title="La partida acabó antes de este turno"
                        style={{ background: 'var(--surface2)', color: 'var(--text-dim)', fontSize: '11px' }}>No cuenta</span>
                    )}
                    {t.bola_en_mano && (
                      <span className="badge" style={{ background: '#3d2c00', color: '#fcd34d', fontSize: '11px' }}>En mano</span>
                    )}
                    {t.repite && (
                      <span className="badge" style={{ background: '#1e3a5f', color: '#93c5fd', fontSize: '11px' }}>Repite turno</span>
                    )}
                    {(() => {
                      const esRespot = !!t.es_respot
                      if (esRespot) return (
                        <span className="badge" style={{ background: 'rgba(127,29,29,.5)', border: '1px solid rgba(252,165,165,.3)', color: '#fca5a5', fontSize: '11px' }}>
                          ⚡ Respot · Bola 9 ilegal
                        </span>
                      )
                      return nombresFaltas(t, faltas).map(nombre => (
                        <span key={nombre} className="badge" style={{ background: 'rgba(127,29,29,.5)', color: '#fca5a5', fontSize: '11px' }}>
                          {nombre}
                        </span>
                      ))
                    })()}
                    {t.falta_id && rachaFaltas[t.id] === 2 && (
                      <span className="badge" style={{ background: 'rgba(245,158,11,.18)', color: '#fbbf24', fontSize: '10px' }}>
                        ⚠ 2 seguidas
                      </span>
                    )}
                    {conFaltaRapida && (
                      <button
                        onClick={() => setFaltaId(poniendoFalta ? null : t.id)}
                        aria-expanded={poniendoFalta}
                        title="Añadir una falta a este turno"
                        style={{
                          background: poniendoFalta ? 'rgba(252,165,165,.1)' : 'none',
                          border: `1px solid ${poniendoFalta ? '#fca5a5' : 'var(--border)'}`,
                          borderRadius: 6, color: '#fca5a5', whiteSpace: 'nowrap', cursor: 'pointer',
                          fontSize: '12px', fontWeight: 600, padding: '4px 10px', lineHeight: 1.4,
                        }}
                      >+ Falta</button>
                    )}
                    {tiro && !editando && (
                      <button
                        onClick={() => setVideoId(viendo ? null : t.id)}
                        title={camaraDifiere(tiro, t) ? 'Ver el tiro · la cámara vio otras bolas' : 'Ver el tiro'}
                        aria-expanded={viendo}
                        style={{
                          background: viendo ? 'var(--accent-bg)' : 'none',
                          border: `1px solid ${viendo ? 'var(--accent)' : camaraDifiere(tiro, t) ? '#fbbf24' : 'var(--border)'}`,
                          borderRadius: 6, color: camaraDifiere(tiro, t) ? '#fbbf24' : 'var(--accent)',
                          fontSize: '12px', padding: '2px 9px', lineHeight: 1.4,
                        }}
                      >▶</button>
                    )}
                    {corregible && confirmarEliminarId === t.id && (
                      <>
                        <span style={{ fontSize: '11px', color: '#fca5a5' }}>¿Eliminar?</span>
                        <button
                          onClick={async () => { setConfirmarEliminarId(null); await handleEliminar(t.id) }}
                          style={{
                            background: 'rgba(252,165,165,.15)', border: '1px solid #fca5a5',
                            borderRadius: 6, color: '#fca5a5', fontSize: '11px',
                            cursor: 'pointer', padding: '2px 8px', lineHeight: 1.4,
                          }}
                        >Sí</button>
                        <button
                          onClick={() => setConfirmarEliminarId(null)}
                          style={{
                            background: 'none', border: '1px solid var(--border)',
                            borderRadius: 6, color: 'var(--text-dim)', fontSize: '11px',
                            cursor: 'pointer', padding: '2px 8px', lineHeight: 1.4,
                          }}
                        >No</button>
                      </>
                    )}
                    {corregible && confirmarEliminarId !== t.id && (
                      <>
                        <button
                          onClick={() => { setEditandoId(editando ? null : t.id); setInsertandoDespuesDe(null); setConfirmarEliminarId(null) }}
                          title="Editar turno"
                          style={{
                            background: editando ? 'var(--accent-bg)' : 'none',
                            border: editando ? '1px solid var(--accent)' : '1px solid var(--border)',
                            borderRadius: 6, color: editando ? 'var(--accent)' : 'var(--text-dim)',
                            fontSize: '12px', cursor: 'pointer', padding: '2px 7px', lineHeight: 1.4,
                            transition: 'background-color .15s, border-color .15s, color .15s',
                          }}
                        >✎</button>
                        <button
                          onClick={() => { setConfirmarEliminarId(t.id); setEditandoId(null); setInsertandoDespuesDe(null) }}
                          title="Eliminar turno"
                          style={{
                            background: 'none', border: '1px solid var(--border)',
                            borderRadius: 6, color: 'var(--text-dim)', fontSize: '12px',
                            cursor: 'pointer', padding: '2px 7px', lineHeight: 1.4,
                            transition: 'background-color .15s, border-color .15s, color .15s',
                          }}
                        >❌</button>
                      </>
                    )}
                  </div>
                </div>

                {!editando && ((t.bolas_metidas?.length ?? 0) > 0 || t.es_respot) && (
                  <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
                    {t.es_respot && (
                      <div style={{ position: 'relative', display: 'inline-flex' }}>
                        <div style={{ opacity: 0.8 }}>
                          <BolaPool numero={9} size={28} />
                        </div>
                        <svg
                          viewBox="0 0 28 28" width={28} height={28}
                          style={{ position: 'absolute', inset: 0, pointerEvents: 'none', filter: 'drop-shadow(0 0 1px #000)' }}
                        >
                          <line x1="5" y1="5" x2="23" y2="23" stroke="#fca5a5" strokeWidth="1.8" strokeLinecap="round"/>
                        </svg>
                      </div>
                    )}
                    {(t.bolas_metidas ?? []).map(n => <BolaPool key={n} numero={n} size={28} />)}
                  </div>
                )}

                {poniendoFalta && (
                  <FaltaRapida turno={t} faltas={faltas} modalidad={partida.modalidad} onGuardar={handleGuardar} />
                )}

                {viendo && <ClipTiro tiro={tiro} turno={t} />}
                {viendo && !editando && !propuesta && (
                  <button
                    className="btn btn-ghost btn-full"
                    onClick={() => { onEntrarEdicion?.(); setEditandoId(t.id); setVideoId(null) }}
                    style={{ marginTop: 8, padding: '7px', fontSize: 13, color: 'var(--text-dim)' }}
                  >✎ Corregir turno</button>
                )}

                {editando && (
                  <EditorTurno
                    turno={t} faltas={faltas} partida={partida}
                    jugadores={jugadores}
                    equipo1Jugadores={equipo1Jugadores}
                    equipo2Jugadores={equipo2Jugadores}
                    onGuardar={handleGuardar}
                    onCancelar={() => setEditandoId(null)}
                  />
                )}
              </div>
            )

            return (
              <div key={t.id}>
                {turnoCard}
                {corregible && turnoAnteriorCronologico && (
                  insertandoAqui ? (
                    <InsertarTurno
                      despuesDe={turnoAnteriorCronologico.numero}
                      partida={partida}
                      jugadores={jugadores}
                      equipo1Jugadores={equipo1Jugadores}
                      equipo2Jugadores={equipo2Jugadores}
                      faltas={faltas}
                      onGuardar={handleInsertar}
                      onCancelar={() => setInsertandoDespuesDe(null)}
                    />
                  ) : (
                    <div style={{ display: 'flex', justifyContent: 'center', padding: '4px 0' }}>
                      <button
                        onClick={() => { setInsertandoDespuesDe(turnoAnteriorCronologico.numero); setEditandoId(null) }}
                        title={`Insertar turno entre #${turnoAnteriorCronologico.numero} y #${t.numero}`}
                        style={{
                          background: 'none', border: '1px dashed var(--border)',
                          borderRadius: 6, color: 'var(--text-dim)', fontSize: '11px',
                          cursor: 'pointer', padding: '2px 20px', lineHeight: 1.8,
                          transition: 'border-color .15s, color .15s',
                        }}
                        onMouseEnter={e => { e.currentTarget.style.borderColor = 'var(--accent)'; e.currentTarget.style.color = 'var(--accent)' }}
                        onMouseLeave={e => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.color = 'var(--text-dim)' }}
                      >＋</button>
                    </div>
                  )
                )}
              </div>
            )
            })
          })()}
        </div>
      )}
    </div>
  )
}
