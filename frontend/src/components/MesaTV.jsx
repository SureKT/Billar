import { useEffect, useRef, useState } from 'react'
import MesaPool from './MesaPool'

// Lo más grande que quepa en su hueco sin deformarse
const ENCUADRE = { position: 'relative', aspectRatio: '9 / 16', width: 'min(100cqw, 56.25cqh)', borderRadius: 14, overflow: 'hidden' }

export function VideoTiro({ tiro, enBucle = false, onFin }) {
  return (
    <video
      key={tiro.id} src={tiro.clip} autoPlay muted playsInline loop={enBucle}
      onEnded={onFin} onError={onFin}
      style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', background: '#000', animation: 'fadeIn .3s ease' }}
    />
  )
}

export function MarcoTV({ titulo, children }) {
  return (
    <div style={{ flex: 1, minHeight: 0, width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
      <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b', letterSpacing: '.1em', whiteSpace: 'nowrap' }}>{titulo}</div>
      <div style={{ flex: 1, minHeight: 0, width: '100%', containerType: 'size', display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
        <div style={ENCUADRE}>{children}</div>
      </div>
    </div>
  )
}

// Las bolas donde quedaron y, en cuanto llega el vídeo de un tiro nuevo, su repetición una vez.
export default function MesaTV({ tiro, metidas, titulo }) {
  const visto = useRef(null)
  const [repeticion, setRepeticion] = useState(null)
  useEffect(() => {
    if (!tiro.clip || visto.current === tiro.id) return
    visto.current = tiro.id
    setRepeticion(tiro)
  }, [tiro.id, tiro.clip])   // eslint-disable-line react-hooks/exhaustive-deps

  // La app manda: una bola apuntada como metida no se dibuja aunque la cámara la viera
  const bolas = Object.fromEntries(Object.entries(tiro.bolas).filter(([n]) => n === '0' || !metidas.includes(Number(n))))
  return (
    <MarcoTV titulo={repeticion ? `REPETICIÓN${titulo ? ` · ${titulo}` : ''}` : 'LA MESA AHORA'}>
      <MesaPool bolas={bolas} />
      {repeticion && <VideoTiro tiro={repeticion} onFin={() => setRepeticion(null)} />}
    </MarcoTV>
  )
}
