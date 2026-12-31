import html2canvas from 'html2canvas'

export async function captureAndShare(element, filename = 'billar', escala = 2) {
  const canvas = await html2canvas(element, {
    backgroundColor: '#0f172a',
    scale: escala,
    useCORS: true,
    logging: false,
    allowTaint: true,
  })

  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => {
      if (!blob) { reject(new Error('No se pudo generar la imagen')); return }

      compartirArchivo(blob, `${filename}.png`).then(resolve, reject)
    }, 'image/png')
  })
}

// Menú de compartir del móvil o, si no lo hay, descarga. El navegador solo da ese menú en
// páginas https: por http se descarga siempre.
export async function compartirArchivo(blob, nombre, texto) {
  const file = new File([blob], nombre, { type: blob.type })
  if (navigator.share && typeof navigator.canShare === 'function' && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: 'Billar Pool', text: texto })
      return 'shared'
    } catch (e) {
      if (e.name === 'AbortError') return 'cancelled'
    }
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = nombre
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return 'downloaded'
}
