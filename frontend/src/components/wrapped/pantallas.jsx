import { CAMPO, dia, horas, juntar, nombreFalta, plural } from '../../utils/wrapped'
import { signoAura } from '../../utils/aura'
import { Cifra, Disco, Ficha, Franja, Lisa, Rayada, u } from './piezas'

const Titulo = ({ children, style }) => <h2 className="wr-titulo" style={style}>{children}</h2>
const fuerte = { fontSize: u(6), fontWeight: 700, lineHeight: 1.25 }
const encima = { position: 'relative' }

function Tiro({ tiro, titulo, quien }) {
  const donde = tiro.bandas ? `la ${tiro.bola} a banda` : `la ${tiro.bola}`
  return (
    <div className="wr-pantalla" style={{ background: CAMPO.verde.fondo, color: '#fff', justifyContent: 'space-between' }}>
      {tiro.clip && (
        <video src={tiro.clip} autoPlay muted playsInline loop
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />
      )}
      {tiro.clip && <div style={{
        position: 'absolute', inset: 0,
        background: 'linear-gradient(rgba(0,0,0,.75), transparent 32%, transparent 62%, rgba(0,0,0,.85))',
      }} />}
      <Titulo style={encima}>{titulo}</Titulo>
      <div style={encima}>
        <div className="wr-num" style={{ fontSize: u(17) }}>{signoAura(tiro.puntos)}</div>
        <div style={{ ...fuerte, marginTop: u(2) }}>de aura{quien ? ` para ${quien}` : ''}</div>
        <div style={{ marginTop: u(1) }}>{quien ? 'Metió' : 'Metiste'} {donde} teniendo otra mucho más fácil. Fue el {dia(tiro.fecha)}.</div>
      </div>
    </div>
  )
}

const boton = (texto, alPulsar) => (
  <button className="wr-boton" onClick={alPulsar} style={{ alignSelf: 'center' }}>{texto}</button>
)

function Persona({ jugador, papel, dato }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: u(5) }}>
      <Ficha jugador={jugador} tam={22} />
      <div style={{ minWidth: 0 }}>
        <div style={{ fontWeight: 700 }}>{papel}</div>
        <div className="wr-titulo" style={{ fontSize: u(8.5), overflowWrap: 'anywhere' }}>{jugador?.nombre}</div>
        <div style={{ marginTop: u(1) }}>{dato}</div>
      </div>
    </div>
  )
}

export function pantallasJugador(j, jugadores, onCompartir) {
  const de = id => jugadores.find(x => x.jugador_id === id)
  const { victima, bestia_negra: bestia, pareja, racha, visita, falta_top: falta, personaje, tiro } = j

  return [
    {
      clave: 'anio', texto: CAMPO.amarilla.texto,
      ver: (
        <Lisa color="amarilla">
          <Titulo>Tu año, {j.nombre}</Titulo>
          <Cifra valor={j.partidas} unidad={j.partidas === 1 ? 'partida' : 'partidas'} />
          <div style={fuerte}>
            <p>{j.victorias ? `Has ganado ${j.victorias}.` : 'Ganar, lo que se dice ganar, ninguna.'}</p>
            <p>{horas(j.minutos)} de mesa en {plural(j.noches, 'quedada', 'quedadas')}.</p>
            <p>{plural(j.bolas, 'bola metida', 'bolas metidas')}.</p>
          </div>
        </Lisa>
      ),
    },
    (racha || visita) && {
      clave: 'momento', texto: CAMPO.azul.texto,
      ver: (
        <Lisa color="azul">
          <Titulo>Tu mejor momento</Titulo>
          {racha && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: u(3) }}>
              <Cifra valor={racha.valor} unidad={racha.valor === 1 ? 'victoria' : 'victorias seguidas'} tam={56} />
              <p>{racha.valor === 1 ? `Fue el ${dia(racha.fecha)}.` : `La última, el ${dia(racha.fecha)}.`}</p>
            </div>
          )}
          {visita && (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: u(3), textAlign: 'right' }}>
              <Cifra valor={visita.valor} unidad={`${visita.valor === 1 ? 'bola' : 'bolas'} sin soltar la mesa`} tam={46} retraso={.25} />
              <p>El {dia(visita.fecha)}.</p>
            </div>
          )}
        </Lisa>
      ),
    },
    (victima || bestia || pareja) && {
      clave: 'gente', texto: CAMPO.morada.texto,
      ver: (
        <Lisa color="morada" style={{ gap: u(11) }}>
          <Titulo>Tu gente</Titulo>
          {victima && <Persona jugador={de(victima.jugador_id)} papel="Víctima favorita"
            dato={`Le has ganado ${victima.ganadas} de ${victima.jugadas}.`} />}
          {bestia && <Persona jugador={de(bestia.jugador_id)} papel="Bestia negra"
            dato={`Te ha ganado ${bestia.jugadas - bestia.ganadas} de ${bestia.jugadas}.`} />}
          {pareja && <Persona jugador={de(pareja.jugador_id)} papel="Mejor pareja"
            dato={`Juntos habéis ganado ${pareja.ganadas} de ${pareja.jugadas}.`} />}
        </Lisa>
      ),
    },
    {
      clave: 'verguenza', texto: CAMPO.roja.texto,
      ver: (
        <Lisa color="roja">
          <Titulo>Tu vergüenza</Titulo>
          {falta
            ? <Cifra valor={falta.veces} unidad={falta.veces === 1 ? 'vez' : 'veces'} />
            : <Cifra valor={0} unidad="faltas" />}
          <div>
            {falta && <p className="wr-titulo" style={{ fontSize: u(7), marginBottom: u(3) }}>{nombreFalta(falta.nombre)}</p>}
            <div style={fuerte}>
              {falta && <p>Es tu falta favorita, de {plural(j.faltas, 'turno', 'turnos')} con falta.</p>}
              <p>{j.perdidas_8
                ? `Y has regalado ${plural(j.perdidas_8, 'partida', 'partidas')} con la 8.`
                : 'Con la 8, eso sí, no has regalado ninguna partida.'}</p>
            </div>
          </div>
        </Lisa>
      ),
    },
    tiro && {
      clave: 'tiro', texto: '#fff', segundos: 12,
      ver: <Tiro tiro={tiro} titulo="Tu tiro del año" />,
    },
    {
      clave: 'personaje', texto: CAMPO.negra.texto,
      ver: (
        <Lisa color="negra" style={{ alignItems: 'center', textAlign: 'center' }}>
          <Disco><span style={{ fontSize: u(32), lineHeight: 1 }}>{personaje.emoji}</span></Disco>
          <div>
            <p style={{ fontWeight: 700 }}>Este año has sido</p>
            <Titulo style={{ marginTop: u(1.5) }}>{personaje.titulo}</Titulo>
          </div>
          <p style={fuerte}>{personaje.frase}</p>
          {boton('Compartir mi año', onCompartir)}
        </Lisa>
      ),
    },
  ].filter(Boolean)
}

export function pantallasGrupo(g, jugadores, anio, onCompartir) {
  const de = id => jugadores.find(x => x.jugador_id === id)
  const { pique, tiro } = g

  return [
    {
      clave: 'anio', texto: CAMPO.negra.fondo,
      ver: (
        <Rayada>
          <Titulo>Vuestro {anio}</Titulo>
          <Franja color="amarilla"><Cifra valor={g.partidas} unidad="partidas" /></Franja>
          <div style={fuerte}>
            <p>{horas(g.minutos)} de mesa en {plural(g.noches, 'quedada', 'quedadas')}.</p>
            <p>{plural(g.bolas, 'bola metida', 'bolas metidas')} y {plural(g.faltas, 'falta', 'faltas')}.</p>
            <p>La quedada más larga, el {dia(g.noche_top.fecha)}: {plural(g.noche_top.partidas, 'partida', 'partidas')}.</p>
          </div>
        </Rayada>
      ),
    },
    pique && {
      clave: 'pique', texto: CAMPO.negra.fondo,
      ver: (
        <Rayada>
          <Titulo>El pique del año</Titulo>
          <Franja color="roja">
            {[[pique.jugador_id, pique.ganadas], [pique.rival_id, pique.perdidas]].map(([id, n], k) => (
              <Cifra key={id} valor={n} unidad={de(id)?.nombre} tam={40} retraso={k * .2} />
            ))}
          </Franja>
          <p style={fuerte}>
            {pique.ganadas === pique.perdidas
              ? `${pique.ganadas + pique.perdidas} partidas y siguen empatados.`
              : `${pique.ganadas + pique.perdidas} partidas y ${de(pique.jugador_id)?.nombre} va por delante.`}
          </p>
        </Rayada>
      ),
    },
    {
      clave: 'premios', texto: CAMPO.morada.texto, segundos: 14,
      ver: (
        <Lisa color="morada">
          <Titulo>Los premios</Titulo>
          <Lista filas={g.premios.map(p => ({
            emoji: p.emoji, arriba: p.titulo, nombre: juntar(p.jugadores.map(id => de(id)?.nombre)), dato: p.valor,
          }))} />
        </Lisa>
      ),
    },
    tiro && {
      clave: 'tiro', texto: '#fff', segundos: 12,
      ver: <Tiro tiro={tiro} titulo="El tiro del año" quien={de(tiro.jugador_id)?.nombre} />,
    },
    {
      clave: 'personajes', texto: CAMPO.azul.texto, segundos: 14,
      ver: (
        <Lisa color="azul">
          <Titulo>Quién es quién</Titulo>
          <Lista filas={jugadores.map(j => ({ emoji: j.personaje.emoji, arriba: j.nombre, nombre: j.personaje.titulo }))} />
        </Lisa>
      ),
    },
    {
      clave: 'fin', texto: CAMPO.negra.texto,
      ver: (
        <Lisa color="negra" style={{ alignItems: 'center', textAlign: 'center' }}>
          <Disco><span className="wr-num" style={{ fontSize: u(34) }}>8</span></Disco>
          <Titulo>Se acabó {anio}</Titulo>
          <p style={fuerte}>Nos vemos en la mesa.</p>
          {boton('Compartir el año', onCompartir)}
        </Lisa>
      ),
    },
  ].filter(Boolean)
}

function Lista({ filas }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: u(4.2) }}>
      {filas.map(f => (
        <div key={f.arriba} style={{ display: 'flex', alignItems: 'center', gap: u(4) }}>
          <div style={{
            width: u(14), height: u(14), borderRadius: '50%', background: '#fff', flexShrink: 0,
            display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: u(7),
          }}>{f.emoji}</div>
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: u(3.8), fontWeight: 600 }}>{f.arriba}{f.dato && ` · ${f.dato}`}</div>
            <div className="wr-titulo" style={{ fontSize: u(5.6), overflowWrap: 'anywhere' }}>{f.nombre}</div>
          </div>
        </div>
      ))}
    </div>
  )
}
