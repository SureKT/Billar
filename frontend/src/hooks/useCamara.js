import { useState, useEffect, useCallback, useRef } from 'react'
import { api } from '../api/client'

// Estado de la cámara de la mesa y su interruptor «Automático». Solo pregunta si `activa`.
export function useCamara(activa) {
  const [camara, setCamara] = useState(null)
  const cambios = useRef(0)   // una lectura empezada antes de tocar el interruptor ya no vale

  useEffect(() => {
    if (!activa) { setCamara(null); return }
    let montado = true
    async function leer() {
      if (document.visibilityState !== 'visible') return
      const n = cambios.current
      try {
        const c = await api.getCamara()
        if (montado && n === cambios.current) setCamara(c)
      } catch { /* sin red: se queda lo último que se supo */ }
    }
    leer()
    const t = setInterval(leer, 3000)
    document.addEventListener('visibilitychange', leer)
    return () => { montado = false; clearInterval(t); document.removeEventListener('visibilitychange', leer) }
  }, [activa])

  const cambiarAutomatico = useCallback(async (activo, partidaId) => {
    cambios.current++
    setCamara(c => c && { ...c, automatico: activo })
    try {
      const c = await api.setAutomatico(activo, partidaId)
      cambios.current++
      setCamara(c)
    } catch (err) {
      setCamara(c => c && { ...c, automatico: !activo })
      throw err
    }
  }, [])

  return { camara, cambiarAutomatico }
}
