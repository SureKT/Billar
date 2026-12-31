import { BolaPool } from './Bola'

// Mesa vista desde arriba con las bolas donde quedaron. Está encuadrada igual que el vídeo
// de cada tiro (9:16, ver vision/clips.py), así que uno puede sustituir al otro sin saltos.
const PROPORCION = 1.93                      // largo / ancho del tapete, como en vision/mesa.py
const TAPETE = { ancho: 72, alto: 72 * PROPORCION * 9 / 16 }                       // % del encuadre
const TRONERAS = [[-1, -1], [101, -1], [-3, 50], [103, 50], [-1, 101], [101, 101]]  // % del tapete
const BOLA = 9.5                             // % del ancho; en la mesa es un 5,4: de lejos no se leería

const centrado = (x, y, ancho) => ({
  position: 'absolute', left: `${x}%`, top: `${y}%`, width: `${ancho}%`, aspectRatio: '1',
  transform: 'translate(-50%, -50%)',
})

// `linea`: recorrido a dibujar, puntos [x, y] en fracción del tapete como las bolas
export default function MesaPool({ bolas, linea, tamano = BOLA }) {
  const x0 = (100 - TAPETE.ancho) / 2, y0 = (100 - TAPETE.alto) / 2
  return (
    <div style={{ position: 'absolute', inset: 0 }}>
      <div style={{
        position: 'absolute', inset: `${y0 - 6.5}% ${x0 - 11}%`,
        borderRadius: 14, background: '#33241c', border: '1px solid #4a372c',
      }} />
      <div style={{
        position: 'absolute', left: `${x0}%`, top: `${y0}%`, width: `${TAPETE.ancho}%`, height: `${TAPETE.alto}%`,
        background: '#9c5359', boxShadow: '0 0 0 5px #7d4147',
      }}>
        {TRONERAS.map(([x, y]) => (
          <div key={`${x},${y}`} style={{ ...centrado(x, y, 13), borderRadius: '50%', background: '#08080b' }} />
        ))}
        {linea?.length > 1 && (
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', overflow: 'visible' }}>
            <polyline points={linea.map(([x, y]) => `${x * 100},${y * 100}`).join(' ')} fill="none"
              stroke="rgba(255,255,255,.65)" strokeWidth="2" strokeDasharray="5 4" vectorEffect="non-scaling-stroke" />
          </svg>
        )}
        {Object.entries(bolas).map(([n, [x, y]]) => (
          <div key={n} className="mesa-bola" style={{ ...centrado(x * 100, y * 100, tamano), transition: 'left .9s ease, top .9s ease' }}>
            <BolaPool numero={Number(n)} />
          </div>
        ))}
      </div>
    </div>
  )
}
