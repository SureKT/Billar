import { useState, useEffect } from 'react'
import { subscribeToast } from '../utils/toast'
import { BolaPool } from './Bola'

const FONDO = {
  logro: 'linear-gradient(135deg, rgba(88,28,135,.95) 0%, rgba(120,53,15,.95) 100%)',
  turno: 'rgba(30,30,40,.97)',
  success: 'rgba(22,101,52,.96)',
  error: 'rgba(127,29,29,.96)',
}

// Mismo orden y colores que la fila del historial: # · jugador · bolas · faltas
function Turno({ msg }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, minHeight: 24 }}>
      <span style={{ whiteSpace: 'nowrap', fontWeight: 700, color: `var(--team${msg.equipo})` }}>
        <span style={{ color: 'var(--text-dim)', fontWeight: 400 }}>#{msg.numero} </span>{msg.nombre}
      </span>
      <span style={{ flex: 1, minWidth: 0, display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 4 }}>
        {msg.bolas.map(n => <BolaPool key={n} numero={n} size={22} />)}
        {msg.faltas.map(f => (
          <span key={f} className="badge" style={{ background: 'rgba(127,29,29,.5)', color: '#fca5a5', fontSize: 11 }}>{f}</span>
        ))}
        {!msg.bolas.length && !msg.faltas.length && <span style={{ color: '#9ca3af', fontWeight: 400 }}>sin bolas</span>}
      </span>
      <span style={{ whiteSpace: 'nowrap', fontSize: 12, color: '#cbd5e1' }}>{msg.sigue}</span>
    </div>
  )
}

export default function ToastContainer() {
  const [toasts, setToasts] = useState([])

  useEffect(() => {
    return subscribeToast(t => {
      // De los turnos solo interesa el último: el siguiente sustituye al anterior
      setToasts(prev => [...(t.type === 'turno' ? prev.filter(x => x.type !== 'turno') : prev), t])
      setTimeout(() => setToasts(prev => prev.filter(x => x.id !== t.id)), t.duration ?? 3000)
    })
  }, [])

  if (toasts.length === 0) return null

  return (
    <div role="status" style={{
      position: 'fixed', bottom: 'max(72px, calc(var(--nav-bottom) + 12px))', left: '50%', transform: 'translateX(-50%)',
      zIndex: 9999, display: 'flex', flexDirection: 'column-reverse', gap: 6,
      alignItems: 'center', pointerEvents: 'none', width: '90%', maxWidth: 380,
    }}>
      {toasts.map(t => (
        <div key={t.id}
          onClick={() => setToasts(prev => prev.filter(x => x.id !== t.id))}
          style={{
          pointerEvents: 'auto', cursor: 'pointer',
          padding: '10px 18px', borderRadius: 10, width: '100%',
          background: FONDO[t.type] ?? FONDO.error,
          border: t.type === 'logro' ? '1px solid rgba(168,85,247,.5)'
            : t.type === 'turno' ? '1px solid var(--border)' : 'none',
          ...(t.type === 'turno' ? { borderLeft: `3px solid var(--team${t.msg.equipo})`, padding: '9px 14px' } : {}),
          color: '#fff', fontSize: 13, fontWeight: 600,
          boxShadow: '0 4px 20px rgba(0,0,0,.5)',
          animation: 'slideUp .2s ease',
          backdropFilter: 'blur(8px)',
          textAlign: ['logro', 'turno'].includes(t.type) ? 'left' : 'center',
        }}>
          {t.type === 'turno' ? <Turno msg={t.msg} /> : t.type === 'logro' && typeof t.msg === 'object' ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{ fontSize: 22, flexShrink: 0 }}>{t.msg.emoji}</span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 10, color: 'rgba(255,255,255,.5)', textTransform: 'uppercase', letterSpacing: '.05em' }}>
                  {t.msg.quien} desbloqueó
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 5, flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 14, fontWeight: 700 }}>{t.msg.nombre}</span>
                  {t.msg.descripcion && (
                    <span style={{ fontSize: 11, color: 'rgba(255,255,255,.45)', fontStyle: 'italic' }}>{t.msg.descripcion}</span>
                  )}
                </div>
                {(t.msg.nivel || t.msg.umbral != null) && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 3 }}>
                    {t.msg.nivel && (
                      <span style={{
                        fontSize: 10, fontWeight: 700, padding: '1px 7px', borderRadius: 8,
                        background: 'rgba(168,85,247,.3)', color: '#e9d5ff',
                        border: '1px solid rgba(168,85,247,.5)',
                      }}>{t.msg.nivel}</span>
                    )}
                    {t.msg.umbral != null && (
                      <span style={{ fontSize: 11, color: '#d8b4fe', fontWeight: 700 }}>
                        {t.msg.umbral.toLocaleString()}
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <>{t.type === 'success' ? '✓ ' : '⚠ '}{t.msg}</>
          )}
        </div>
      ))}
    </div>
  )
}
