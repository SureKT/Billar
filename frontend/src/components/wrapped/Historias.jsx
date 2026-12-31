import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMediaQuery } from '../../hooks/useMediaQuery'
import './wrapped.css'

const MANTENER_MS = 250     // más que esto es «déjame leer», no «pasa»

// Pantallas completas que se pasan solas, tocando a los lados o con las flechas.
// pantallas: [{ clave, texto (color), segundos?, ver }], `ver` es lo que se pinta.
// `parado`: hay algo encima (la imagen para compartir). Va fuera de #root, que en desktop tiene zoom.
export default function Historias({ titulo, pantallas, parado, onCerrar }) {
  const [i, setI] = useState(0)
  const [pulsado, setPulsado] = useState(false)
  const desde = useRef(0)
  const sinMovimiento = useMediaQuery('(prefers-reduced-motion: reduce)')
  const ultima = pantallas.length - 1
  const actual = pantallas[i]

  const ir = paso => setI(n => Math.max(0, Math.min(ultima, n + paso)))

  useEffect(() => {
    if (parado) return
    const tecla = e => {
      if (e.key === 'ArrowRight') ir(1)
      else if (e.key === 'ArrowLeft') ir(-1)
      else if (e.key === 'Escape') onCerrar()
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  })

  useEffect(() => {
    const antes = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = antes }
  }, [])

  const zona = (paso, etiqueta, estilo) => (
    <button
      className="wr-zona" aria-label={etiqueta} style={estilo}
      onPointerDown={() => { desde.current = Date.now(); setPulsado(true) }}
      onPointerUp={() => setPulsado(false)}
      onPointerLeave={() => setPulsado(false)}
      onPointerCancel={() => setPulsado(false)}
      onContextMenu={e => e.preventDefault()}
      onClick={e => { if (e.detail === 0 || Date.now() - desde.current < MANTENER_MS) ir(paso) }}
    />
  )

  return createPortal(
    <div
      className="wr-fondo" role="dialog" aria-modal="true" aria-label={titulo}
      // Que tirar hacia abajo no recargue la página (PullToRefresh escucha más arriba)
      onTouchStart={e => e.nativeEvent.stopPropagation()}
    >
      <div className="wr-marco">
        {zona(-1, 'Anterior', { left: 0, width: '32%' })}
        {zona(1, 'Siguiente', { right: 0, width: '68%' })}
        <div key={actual.clave} aria-live="polite">{actual.ver}</div>

        <div className="wr-barras" style={{ color: actual.texto }}>
          {pantallas.map((p, n) => (
            <span key={p.clave}>
              {n <= i && (
                <i
                  key={n === i ? `ahora-${i}` : 'vista'}
                  style={n === i && i < ultima && !sinMovimiento ? {
                    animation: `wr-llenar ${p.segundos ?? 8}s linear both`,
                    animationPlayState: pulsado || parado ? 'paused' : 'running',
                  } : undefined}
                  onAnimationEnd={() => ir(1)}
                />
              )}
            </span>
          ))}
        </div>
        <div style={{
          position: 'absolute', top: 'calc(env(safe-area-inset-top, 0px) + 18px)', left: 14, right: 4,
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          color: actual.texto, pointerEvents: 'none',
        }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>{titulo}</span>
          <button onClick={onCerrar} aria-label="Cerrar" style={{
            width: 44, height: 44, background: 'none', color: 'inherit', fontSize: 20, pointerEvents: 'auto',
          }}>✕</button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
