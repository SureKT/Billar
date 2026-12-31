import { parseFecha } from './fecha'

// Colores de las bolas, como en components/Bola.jsx: cada pantalla es una bola vista de cerca
export const TINTA = '#111111'
export const HUESO = '#f6f3ea'
export const CAMPO = {
  amarilla: { fondo: '#f5c800', texto: TINTA },
  azul:     { fondo: '#1a5fa8', texto: '#ffffff' },
  roja:     { fondo: '#c62525', texto: '#ffffff' },
  morada:   { fondo: '#6b2f8a', texto: '#ffffff' },
  verde:    { fondo: '#1a7a3a', texto: '#ffffff' },
  negra:    { fondo: TINTA,     texto: '#ffffff' },
}

// En enero todavía se mira el del año que acaba de terminar
export function anioWrapped(hoy = new Date()) {
  return hoy.getMonth() === 0 ? hoy.getFullYear() - 1 : hoy.getFullYear()
}

// Del 15 de diciembre al 31 de enero se anuncia en Inicio
export function temporadaWrapped(hoy = new Date()) {
  return hoy.getMonth() === 0 || (hoy.getMonth() === 11 && hoy.getDate() >= 15)
}

export const plural = (n, uno, varios) => `${n.toLocaleString('es-ES')} ${n === 1 ? uno : varios}`

export function horas(minutos) {
  const h = Math.floor(minutos / 60), m = minutos % 60
  if (!h) return `${m} min`
  return m ? `${h} h ${m} min` : `${h} h`
}

export const dia = fecha => parseFecha(fecha).toLocaleDateString('es-ES', { day: 'numeric', month: 'long' })

// «Blanca dentro (Scratch)» → «Blanca dentro»
export const nombreFalta = nombre => nombre.replace(/ \(.*\)$/, '')

export const juntar = nombres => nombres.length < 2 ? nombres.join('') : `${nombres.slice(0, -1).join(', ')} y ${nombres.at(-1)}`
