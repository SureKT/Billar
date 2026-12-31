// Puntos de Elo de un jugador, iguales en todas partes. El «?» avisa de que aún son pocas partidas.
export default function PuntosElo({ elo, size = 12, color = 'var(--text-dim)' }) {
  return (
    <span
      title={elo.provisional ? 'Elo provisional: aún ha jugado pocas partidas' : 'Elo'}
      style={{ fontSize: size, fontWeight: 700, color, fontVariantNumeric: 'tabular-nums', flexShrink: 0 }}
    >{elo.puntos}{elo.provisional && '?'}</span>
  )
}
