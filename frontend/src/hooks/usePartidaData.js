import { useState, useEffect, useCallback, useRef } from 'react'
import { api } from '../api/client'
import { escucharPartida } from '../api/eventos'

export function usePartidaData(id, { onTurnoCamara } = {}) {
  const [partida, setPartida]       = useState(null)
  const [estado, setEstado]         = useState(null)
  const [turnos, setTurnos]         = useState([])
  const [tiros, setTiros]           = useState([])
  const [jugadores, setJugadores]   = useState([])
  const [faltas, setFaltas]         = useState([])
  const [stats, setStats]           = useState([])
  const [loading, setLoading]       = useState(true)
  const [ultimoReload, setUltimoReload] = useState(null)

  const reload = useCallback(async (showSpinner = false) => {
    if (showSpinner) setLoading(true)
    try {
      const [p, t, j, f, s, v] = await Promise.all([
        api.getPartida(id),
        api.getTurnos(id),
        api.getJugadores(),
        api.getFaltas(),
        api.getAllStats(),
        api.getTiros(id).catch(() => []),   // el vídeo es un extra: sin él la partida va igual
      ])
      setPartida(p)
      setTurnos(Array.isArray(t) ? t : [])
      setJugadores(Array.isArray(j) ? j : [])
      setFaltas(Array.isArray(f) ? f : [])
      setStats(Array.isArray(s) ? s : [])
      setTiros(Array.isArray(v) ? v : [])
      if (p) {
        const e = await api.getEstadoPartida(id)
        setEstado(e)
      }
      setUltimoReload(new Date())
    } catch (err) {
      console.error('reload error:', err)
      throw err
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => { reload(true) }, [reload])

  useEffect(() => {
    function onFocus() { reload().catch(console.error) }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [reload])

  // En directo: cualquier cambio de la partida, lo haga quien lo haga
  const avisar = useRef(onTurnoCamara)
  useEffect(() => { avisar.current = onTurnoCamara })
  useEffect(() => {
    if (!id) return
    return escucharPartida(id, {
      onCambio: () => reload().catch(() => {}),
      onTurno: t => avisar.current?.(t),
    })
  }, [id, reload])

  // Polling cada 15 s como fallback (multidispositivo, por si el SSE falla)
  useEffect(() => {
    if (!partida || partida.estado !== 'en_curso') return
    const timer = setInterval(() => { reload().catch(() => {}) }, 15_000)
    return () => clearInterval(timer)
  }, [partida?.estado, reload])

  return { partida, estado, turnos, tiros, jugadores, faltas, stats, loading, reload, ultimoReload }
}
