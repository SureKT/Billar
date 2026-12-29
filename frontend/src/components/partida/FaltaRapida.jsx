import { useState } from 'react'
import { ChipFalta } from './SelectorFaltas'
import { FALTAS_AUTO, bolasCaidas, faltasApuntadas } from '../../utils/faltas'

// Faltas que la cámara no ve, en el último turno: un toque la pone (o la quita) y guarda.
export default function FaltaRapida({ turno, faltas, modalidad, onGuardar }) {
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState(null)
  const apuntadas = faltasApuntadas(turno, faltas)
  const frecuencia = modalidad === 'bola9' ? 'frecuencia_bola9' : 'frecuencia_bola8'
  const opciones = faltas
    .filter(f => !FALTAS_AUTO.includes(f.nombre))
    .sort((a, b) => (b[frecuencia] ?? 0) - (a[frecuencia] ?? 0))

  async function alternar(id) {
    setGuardando(true); setError(null)
    try {
      await onGuardar(turno.id, {
        bolas_metidas: bolasCaidas(turno),
        falta_ids: apuntadas.includes(id) ? apuntadas.filter(x => x !== id) : [...apuntadas, id],
      })
    } catch (e) {
      setError(e.message)
      setGuardando(false)
    }
  }

  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 10, opacity: guardando ? .5 : 1 }}>
      {opciones.map(f => (
        <ChipFalta key={f.id} sel={apuntadas.includes(f.id)} grande disabled={guardando} onClick={() => alternar(f.id)}>
          {f.nombre}
        </ChipFalta>
      ))}
      {error && <p style={{ width: '100%', fontSize: 12, color: '#fca5a5', margin: 0 }}>⚠ {error}</p>}
    </div>
  )
}
