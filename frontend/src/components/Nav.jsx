import { useEffect, useRef } from 'react'
import { NavLink } from 'react-router-dom'
import { useMediaQuery } from '../hooks/useMediaQuery'

const LINKS = [
  { to: '/',          end: true,  icon: '🎱', label: 'Partidas' },
  { to: '/nueva',     end: false, icon: '＋', label: 'Nueva', destacado: true },
  { to: '/stats',     end: false, icon: '📊', label: 'Stats' },
  { to: '/torneos',   end: false, icon: '🏆', label: 'Torneos' },
  { to: '/jugadores', end: false, icon: '👤', label: 'Jugadores' },
  { to: '/logros',    end: false, icon: '🏅', label: 'Logros' },
]

export default function Nav() {
  const desktop = useMediaQuery('(min-width: 1024px)')
  return desktop ? <NavSidebar /> : <NavMovil />
}

// ── Desktop: sidebar lateral fijo ──────────────────────────────────────────────
function NavSidebar() {
  useEffect(() => {
    // La sidebar va al lado: nada que esquivar arriba ni abajo
    document.documentElement.style.setProperty('--nav-height', '0px')
    document.documentElement.style.setProperty('--nav-bottom', '0px')
  }, [])

  const linkStyle = (isActive, destacado) => ({
    display: 'flex', alignItems: 'center', gap: 10,
    padding: '9px 12px', borderRadius: 8,
    fontSize: 14, fontWeight: 600,
    color: isActive ? 'var(--accent)' : destacado ? 'var(--text)' : 'var(--text-dim)',
    background: isActive ? 'var(--accent-bg)' : destacado ? 'rgba(6,182,212,.07)' : 'transparent',
    transition: 'background .15s, color .15s',
  })

  const icono = (emoji) => (
    <span style={{ width: 20, textAlign: 'center', fontSize: 15, flexShrink: 0 }}>{emoji}</span>
  )

  return (
    <nav style={{
      width: 200, flexShrink: 0,
      position: 'sticky', top: 0, height: 'calc(100dvh / var(--zoom, 1))', overflowY: 'auto',
      display: 'flex', flexDirection: 'column', gap: 2,
      padding: '20px 12px',
      background: 'var(--surface)', borderRight: '1px solid var(--border)',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '0 12px', marginBottom: 18 }}>
        <span style={{ fontSize: 20 }}>🎱</span>
        <span style={{ fontSize: 16, fontWeight: 800, letterSpacing: '.02em' }}>Billar</span>
      </div>
      {LINKS.map(l => (
        <NavLink key={l.to} to={l.to} end={l.end} style={({ isActive }) => linkStyle(isActive, l.destacado)}>
          {icono(l.icon)}
          {l.label}
        </NavLink>
      ))}
      <NavLink to="/entrenador" style={({ isActive }) => linkStyle(isActive, false)}>
        {icono('🎯')}
        Entrenador
      </NavLink>
      <NavLink to="/reglas" style={({ isActive }) => linkStyle(isActive, false)}>
        {icono('📖')}
        Reglas
      </NavLink>
      <div style={{ flex: 1 }} />
      <NavLink to="/tv" style={({ isActive }) => linkStyle(isActive, false)}>
        {icono('📺')}
        Modo TV
      </NavLink>
    </nav>
  )
}

// ── Móvil: barra inferior, al alcance del pulgar ───────────────────────────────
// Altura constante: cada destino está siempre en el mismo sitio.
function NavMovil() {
  const navRef = useRef(null)

  // Lo que flota abajo (avisos, deshacer) se apoya en --nav-bottom: se mide porque incluye
  // la zona de gestos del móvil
  useEffect(() => {
    document.documentElement.style.removeProperty('--nav-height')
    const medir = new ResizeObserver(() =>
      document.documentElement.style.setProperty('--nav-bottom', `${navRef.current?.offsetHeight ?? 0}px`))
    medir.observe(navRef.current)
    return () => medir.disconnect()
  }, [])

  const linkStyle = (isActive, destacado) => ({
    flex: 1, minWidth: 0,
    display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 3,
    padding: '7px 0 8px',
    fontSize: 11, lineHeight: '14px', fontWeight: 600, whiteSpace: 'nowrap',
    color: isActive ? 'var(--accent)' : destacado ? 'var(--text)' : 'var(--text-dim)',
    background: destacado ? 'rgba(6,182,212,.07)' : 'transparent',
    borderTop: `2px solid ${isActive ? 'var(--accent)' : 'transparent'}`,
    transition: 'color .15s, border-color .15s',
  })

  return (
    <nav ref={navRef} style={{
      order: 1,                      // detrás de <main>: ocupa su sitio al final de la página
      position: 'sticky', bottom: 0, zIndex: 100,
      display: 'flex',
      background: 'var(--surface)', borderTop: '1px solid var(--border)',
      paddingBottom: 'env(safe-area-inset-bottom, 0px)',
    }}>
      {LINKS.map(l => (
        <NavLink key={l.to} to={l.to} end={l.end} style={({ isActive }) => linkStyle(isActive, l.destacado)}>
          <span style={{
            height: 22, display: 'flex', alignItems: 'center',
            fontSize: l.destacado ? 22 : 18, color: l.destacado ? '#4ade80' : undefined,
          }}>{l.icon}</span>
          {l.label}
        </NavLink>
      ))}
    </nav>
  )
}
