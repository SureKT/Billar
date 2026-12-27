const AMBAR = '#fbbf24'

// Interruptor «Automático»: la cámara apunta los turnos. Solo existe mientras emite.
export default function BarraCamara({ camara, partida, hayTurnos, onCambiar }) {
  const sigue = camara?.partida_id === partida.id
  if (!camara) return null

  if (!camara.emitiendo) {
    // Se ha cortado mientras apuntaba: sin aviso nadie sabría que hay que volver a apuntar
    if (!camara.automatico || !sigue) return null
    return (
      <div role="status" style={{
        padding: '8px 12px', borderRadius: 8, fontSize: 13, fontWeight: 600,
        background: 'rgba(245,158,11,.12)', border: '1px solid rgba(245,158,11,.35)', color: AMBAR,
      }}>Cámara sin señal · apunta a mano</div>
    )
  }

  const { automatico } = camara
  const perdida = automatico && !sigue && hayTurnos
  const texto = !automatico ? 'apuntas tú'
    : sigue ? 'apunta la cámara'
    : hayTurnos ? 'no vio el saque'
    : 'esperando el saque'
  const color = !automatico ? 'var(--text-dim)' : sigue ? '#86efac' : AMBAR

  return (
    <div className="card" style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px 6px 14px' }}>
      <span aria-hidden="true" style={{
        width: 8, height: 8, borderRadius: '50%', background: color, flexShrink: 0,
        animation: automatico && sigue ? 'pulse 2s ease-in-out infinite' : 'none',
      }} />
      <span id="automatico" style={{ fontSize: 14, fontWeight: 700 }}>Automático</span>
      <span role="status" style={{ flex: 1, minWidth: 0, whiteSpace: 'nowrap', fontSize: 12, color: perdida ? AMBAR : 'var(--text-dim)' }}>{texto}</span>
      {perdida && (
        <button
          className="btn btn-ghost" onClick={() => onCambiar(true)}
          title="Que la cámara siga esta partida desde el próximo tiro"
          style={{ padding: '6px 10px', fontSize: 12, color: 'var(--accent)', flexShrink: 0 }}
        >Seguir</button>
      )}
      <button
        role="switch" aria-checked={automatico} aria-labelledby="automatico"
        onClick={() => onCambiar(!automatico)}
        style={{ background: 'none', border: 'none', padding: '8px 6px', cursor: 'pointer', flexShrink: 0, lineHeight: 0 }}
      >
        <span style={{
          display: 'block', width: 44, height: 26, borderRadius: 13, position: 'relative',
          background: automatico ? 'var(--accent)' : 'var(--surface2)',
          border: `1px solid ${automatico ? 'var(--accent)' : 'var(--border)'}`,
          transition: 'background-color .15s, border-color .15s',
        }}>
          <span style={{
            position: 'absolute', top: 2, left: 2, width: 20, height: 20, borderRadius: '50%',
            background: automatico ? '#fff' : 'var(--text-dim)',
            transform: automatico ? 'translateX(18px)' : 'none', transition: 'transform .15s',
          }} />
        </span>
      </button>
    </div>
  )
}
