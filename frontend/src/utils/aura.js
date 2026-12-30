export const signoAura = p => `${p > 0 ? '+' : p < 0 ? '−' : ''}${Math.abs(p).toLocaleString('es-ES')}`
export const colorAura = p => (p > 0 ? '#c4b5fd' : p < 0 ? '#fca5a5' : 'var(--text-dim)')
