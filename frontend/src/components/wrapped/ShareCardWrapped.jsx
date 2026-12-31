import { CAMPO, HUESO, TINTA, horas, juntar, nombreFalta, plural } from '../../utils/wrapped'
import { signoAura } from '../../utils/aura'

// Sin variables CSS ni unidades relativas: html2canvas no las entiende
const NUM = { fontFamily: "'Unbounded', system-ui, sans-serif", fontWeight: 800, letterSpacing: '-.03em' }

function Franja({ color, grande, children }) {
  const { fondo, texto } = CAMPO[color]
  return (
    <div style={{ background: fondo, color: texto, padding: '10px 18px 11px', display: 'flex', alignItems: 'center', gap: 14 }}>
      <div style={{ ...NUM, fontSize: 23, lineHeight: '30px', width: 88, flexShrink: 0 }}>{grande}</div>
      <div style={{ fontSize: 13, lineHeight: '18px', fontWeight: 600 }}>{children}</div>
    </div>
  )
}

function Tarjeta({ disco, encima, titulo, pie, children }) {
  return (
    <div style={{ background: TINTA, color: '#fff', width: 340, fontFamily: 'system-ui, -apple-system, sans-serif' }}>
      <div style={{ padding: '22px 18px 18px', display: 'flex', alignItems: 'center', gap: 16 }}>
        <div style={{
          width: 92, height: 92, borderRadius: '50%', background: HUESO, color: TINTA, flexShrink: 0,
          textAlign: 'center', lineHeight: '92px', ...disco.estilo,
        }}>{disco.texto}</div>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 14, fontWeight: 700, lineHeight: '18px' }}>{encima}</div>
          <div style={{ ...NUM, fontSize: 21, lineHeight: '26px', marginTop: 3 }}>{titulo}</div>
        </div>
      </div>
      {children}
      <div style={{ padding: '12px 18px 14px', fontSize: 12, lineHeight: '16px', fontWeight: 600, color: '#c9c9c9' }}>{pie}</div>
    </div>
  )
}

export function TarjetaJugador({ j, jugadores, anio }) {
  const de = id => jugadores.find(x => x.jugador_id === id)?.nombre
  const { racha, visita, victima, bestia_negra: bestia, pareja, falta_top: falta, tiro, personaje } = j
  const gente = [victima && `Víctima favorita: ${de(victima.jugador_id)}`, bestia && `Bestia negra: ${de(bestia.jugador_id)}`,
    pareja && `Mejor pareja: ${de(pareja.jugador_id)}`].filter(Boolean)
  return (
    <Tarjeta disco={{ texto: personaje.emoji, estilo: { fontSize: 46 } }} encima={`${j.nombre} en ${anio}`}
      titulo={personaje.titulo} pie={personaje.frase}>
      <Franja color="amarilla" grande={`${j.victorias}/${j.partidas}`}>
        <div>partidas ganadas</div><div>{horas(j.minutos)} de mesa y {plural(j.bolas, 'bola', 'bolas')}</div>
      </Franja>
      {racha && <Franja color="azul" grande={racha.valor}>
        <div>{racha.valor === 1 ? 'victoria' : 'victorias seguidas'}</div>
        {visita && <div>Mejor turno: {plural(visita.valor, 'bola', 'bolas')}</div>}
      </Franja>}
      {gente.length > 0 && <Franja color="morada" grande="VS">{gente.map(g => <div key={g}>{g}</div>)}</Franja>}
      <Franja color="roja" grande={`×${falta?.veces ?? 0}`}>
        <div>{falta ? nombreFalta(falta.nombre) : 'Ni una falta'}</div>
        <div>{plural(j.perdidas_8, 'partida regalada', 'partidas regaladas')} con la 8</div>
      </Franja>
      {tiro && <Franja color="verde" grande={signoAura(tiro.puntos)}>
        <div>de aura en su tiro del año</div>
      </Franja>}
    </Tarjeta>
  )
}

export function TarjetaGrupo({ g, jugadores, anio }) {
  const de = id => jugadores.find(x => x.jugador_id === id)?.nombre
  const colores = ['amarilla', 'azul', 'morada', 'verde', 'roja', 'negra']
  return (
    <Tarjeta disco={{ texto: g.partidas, estilo: { ...NUM, fontSize: 38 } }} encima={`Billar en ${anio}`}
      titulo="El año del grupo"
      pie={`${plural(g.partidas, 'partida', 'partidas')}, ${horas(g.minutos)} de mesa, ${plural(g.bolas, 'bola', 'bolas')} y ${plural(g.faltas, 'falta', 'faltas')}.`}>
      {g.premios.map((p, i) => {
        const { fondo, texto } = CAMPO[colores[i % colores.length]]
        return (
          <div key={p.titulo} style={{ background: fondo, color: texto, padding: '8px 18px 9px', display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{ fontSize: 24, lineHeight: '34px', width: 32, flexShrink: 0 }}>{p.emoji}</div>
            <div>
              <div style={{ fontSize: 12, lineHeight: '16px', fontWeight: 600 }}>{p.titulo} · {p.valor}</div>
              <div style={{ ...NUM, fontSize: 16, lineHeight: '21px' }}>{juntar(p.jugadores.map(de))}</div>
            </div>
          </div>
        )
      })}
    </Tarjeta>
  )
}
