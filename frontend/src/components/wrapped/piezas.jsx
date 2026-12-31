import { CAMPO, HUESO, TINTA } from '../../utils/wrapped'

export const u = n => `calc(var(--u) * ${n})`

export function Disco({ tam = 62, retraso = 0, style, children }) {
  return (
    <div className="wr-disco" style={{ width: u(tam), height: u(tam), animationDelay: `${retraso}s`, ...style }}>
      {children}
    </div>
  )
}

// Número grande con su unidad debajo, dentro del círculo
export function Cifra({ valor, unidad, tam = 62, retraso }) {
  const largo = String(valor).length
  return (
    <Disco tam={tam} retraso={retraso}>
      <span className="wr-num" style={{ fontSize: u(tam * (largo < 3 ? .42 : .3)) }}>{valor}</span>
      <span style={{ fontSize: u(Math.max(3.4, tam * .07)), fontWeight: 700, marginTop: u(tam * .04), maxWidth: '76%', lineHeight: 1.15 }}>{unidad}</span>
    </Disco>
  )
}

export function Lisa({ color, children, style }) {
  const { fondo, texto } = CAMPO[color]
  return <div className="wr-pantalla" style={{ background: fondo, color: texto, ...style }}>{children}</div>
}

// Bola rayada: hueso, con el contenido principal dentro de una franja de color de lado a lado
export function Rayada({ children }) {
  return <div className="wr-pantalla" style={{ background: HUESO, color: TINTA }}>{children}</div>
}

export function Franja({ color, children }) {
  return (
    <div style={{
      background: CAMPO[color].fondo, margin: `0 ${u(-8)}`, padding: `${u(8)} ${u(8)}`,
      display: 'flex', justifyContent: 'space-evenly',
    }}>{children}</div>
  )
}

export function Ficha({ jugador, tam = 19 }) {
  return (
    <div className="wr-num" style={{
      width: u(tam), height: u(tam), borderRadius: '50%', flexShrink: 0,
      background: jugador?.color || '#cbd5e1', color: TINTA, border: `${u(tam * .07)} solid #fff`,
      display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: u(tam * .32),
    }}>
      {(jugador?.nombre ?? '?').slice(0, 2)}
    </div>
  )
}
