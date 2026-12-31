import { useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { useApi } from '../hooks/useApi'
import { useMediaQuery } from '../hooks/useMediaQuery'
import AvatarJugador from '../components/AvatarJugador'
import SharePreview from '../components/SharePreview'
import { SkeletonList } from '../components/Skeleton'
import Historias from '../components/wrapped/Historias'
import { pantallasGrupo, pantallasJugador } from '../components/wrapped/pantallas'
import { TarjetaGrupo, TarjetaJugador } from '../components/wrapped/ShareCardWrapped'
import { anioWrapped, plural } from '../utils/wrapped'

const GRUPO = 'grupo'

export default function Wrapped() {
  const { anio = String(anioWrapped()), quien } = useParams()
  const { data, loading, error } = useApi(() => api.getWrapped(anio), [anio])
  const [compartiendo, setCompartiendo] = useState(false)
  const navigate = useNavigate()
  const desktop = useMediaQuery('(min-width: 1024px)')

  if (loading) return <SkeletonList n={5} />
  if (error) return <p style={{ color: 'var(--accent)', padding: '20px 0' }}>Error: {error}</p>
  if (!data.grupo) return <p className="empty">En {anio} no se terminó ninguna partida.</p>

  const { grupo, jugadores } = data
  const jugador = jugadores.find(j => String(j.jugador_id) === quien)
  if (quien && quien !== GRUPO && !jugador) return <Navigate to={`/wrapped/${anio}`} replace />

  const fila = (clave, avatar, nombre, dato) => (
    <button key={clave} className="hoverable" onClick={() => navigate(`/wrapped/${anio}/${clave}`)} style={{
      display: 'flex', alignItems: 'center', gap: 12, width: '100%', padding: '10px 14px', textAlign: 'left',
      background: 'var(--surface)', color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 'var(--radius)',
    }}>
      {avatar}
      <span style={{ flex: 1, minWidth: 0, fontSize: 15, fontWeight: 700, overflowWrap: 'anywhere' }}>{nombre}</span>
      <span style={{ fontSize: 13, color: 'var(--text-dim)', flexShrink: 0 }}>{dato}</span>
      <span aria-hidden="true" style={{ color: 'var(--text-dim)' }}>›</span>
    </button>
  )

  const compartir = () => setCompartiendo(true)
  // Cerrar vuelve a la lista; entrar directamente por un enlace no deja atrás otra página
  const cerrar = () => navigate(`/wrapped/${anio}`, { replace: true })

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, ...(desktop && { maxWidth: 560, margin: '0 auto', width: '100%' }) }}>
      <h1 style={{ fontSize: 20, fontWeight: 800, marginBottom: 6 }}>Wrapped {anio}</h1>
      {fila(GRUPO, <span style={{ width: 36, textAlign: 'center', fontSize: 24 }}>🎱</span>, 'El grupo', plural(grupo.partidas, 'partida', 'partidas'))}
      {jugadores.map(j => fila(j.jugador_id, <AvatarJugador nombre={j.nombre} color={j.color} size={36} />,
        j.nombre, plural(j.partidas, 'partida', 'partidas')))}

      {quien && (
        <Historias
          key={quien}
          titulo={`${jugador?.nombre ?? 'El grupo'} · Wrapped ${anio}`}
          pantallas={jugador
            ? pantallasJugador(jugador, jugadores, compartir)
            : pantallasGrupo(grupo, jugadores, anio, compartir)}
          parado={compartiendo}
          onCerrar={cerrar}
        />
      )}
      <SharePreview open={compartiendo} onClose={() => setCompartiendo(false)} escala={3}
        filename={`wrapped-${anio}-${(jugador?.nombre ?? GRUPO).toLowerCase().replace(/\s+/g, '-')}`}>
        {jugador
          ? <TarjetaJugador j={jugador} jugadores={jugadores} anio={anio} />
          : <TarjetaGrupo g={grupo} jugadores={jugadores} anio={anio} />}
      </SharePreview>
    </div>
  )
}
