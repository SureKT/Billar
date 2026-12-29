import { BolaPool } from '../Bola'
import { bolasCaidas } from '../../utils/faltas'

// ¿La cámara vio las mismas bolas que tiene apuntadas el turno?
export function camaraDifiere(tiro, turno) {
  if (!tiro || !turno) return false
  const orden = l => [...(l ?? [])].sort((a, b) => a - b).join()
  return orden(tiro.metidas) !== orden(bolasCaidas(turno))
}

export function CamaraVio({ tiro, size = 20 }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, flexWrap: 'wrap', fontSize: 12, fontWeight: 600, color: '#fbbf24' }}>
      La cámara vio
      {tiro.metidas.length > 0
        ? tiro.metidas.map(n => <BolaPool key={n} numero={n} size={size} />)
        : <span>0 bolas</span>}
    </span>
  )
}

// Vídeo de un tiro dentro de su turno. Sin audio (no se graba), en bucle.
export default function ClipTiro({ tiro, turno }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, marginTop: 8 }}>
      <video
        key={tiro.id} src={tiro.clip}
        controls autoPlay muted playsInline loop
        style={{
          // Alto máximo 70 % de la pantalla, puesto como ancho para no dejar franjas negras
          width: 'min(100%, 300px, calc(70dvh / var(--zoom, 1) * 9 / 16))',
          aspectRatio: '9 / 16', display: 'block',
          borderRadius: 8, background: '#000',
        }}
      />
      {camaraDifiere(tiro, turno) && <CamaraVio tiro={tiro} />}
    </div>
  )
}
