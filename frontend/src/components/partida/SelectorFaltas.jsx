import { FALTAS_AUTO } from '../../utils/faltas'

export function ChipFalta({ sel, tono = FALTA, grande = false, disabled = false, onClick, children }) {
  return (
    <button onClick={onClick} disabled={disabled} aria-pressed={sel} style={{
      padding: grande ? '8px 12px' : '4px 10px', borderRadius: 8, fontSize: grande ? '13px' : '12px', fontWeight: 600,
      border: sel ? `1.5px solid ${tono.color}` : '1px solid var(--border)',
      background: sel ? tono.fondo : 'var(--surface)',
      color: sel ? tono.color : 'var(--text-dim)', cursor: 'pointer',
    }}>{children}</button>
  )
}

const NINGUNA = { color: 'var(--accent)', fondo: 'var(--accent-bg)' }
const FALTA   = { color: '#fca5a5', fondo: 'rgba(252,165,165,.1)' }

// Faltas de un turno al editarlo o insertarlo: puede haber varias a la vez.
export default function SelectorFaltas({ faltas, seleccionadas, onChange }) {
  const alternar = id => onChange(
    seleccionadas.includes(id) ? seleccionadas.filter(x => x !== id) : [...seleccionadas, id])
  return (
    <div>
      <p style={{ fontSize: '11px', color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '.04em', marginBottom: 6 }}>
        Faltas
      </p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
        <ChipFalta sel={seleccionadas.length === 0} tono={NINGUNA} onClick={() => onChange([])}>Sin falta</ChipFalta>
        {(faltas ?? []).filter(f => !FALTAS_AUTO.includes(f.nombre)).map(f => (
          <ChipFalta key={f.id} sel={seleccionadas.includes(f.id)} onClick={() => alternar(f.id)}>{f.nombre}</ChipFalta>
        ))}
      </div>
    </div>
  )
}
