"""Lógica del seguidor de tiros con observaciones sintéticas (sin imágenes)."""
import itertools
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bolas import COLORES, ESCALA_OCUPADO, RADIO, Bola, color_de  # noqa: E402
from mesa import SALIDA_ALTO, SALIDA_ANCHO  # noqa: E402
from tiros import OBS_HZ, Observacion, SeguidorPartida, montaje  # noqa: E402

FORMA = (SALIDA_ALTO // ESCALA_OCUPADO, SALIDA_ANCHO // ESCALA_OCUPADO)
DT = 1 / OBS_HZ


def bola(n: int, x: float, y: float) -> Bola:
    """Bola con rasgos de libro para el número n."""
    b = Bola(x=x, y=y, extra={"lleno": 1.0, "grupo": 1})
    if n == 0:
        b.blanco, b.extra["fuerte"], b.brillo = 0.9, 0.0, 230
    elif n == 8:
        b.blanco, b.negro, b.brillo, b.tono, b.extra["fuerte"] = 0.08, 0.7, 12, 0, 0.2
    else:
        tono, b_min, b_max = COLORES[color_de(n)]
        b.tono, b.brillo = tono, (b_min + b_max) / 2
        b.blanco, b.extra["fuerte"] = (0.03, 0.85) if n < 8 else (0.45, 0.45)
    return b


def disperso() -> dict[int, tuple[float, float]]:
    """16 bolas separadas por la mesa."""
    return {n: (100 + (n % 4) * 170, 150 + (n // 4) * 330) for n in range(16)}


def triangulo() -> dict[int, tuple[float, float]]:
    pos, n = {}, 1
    for fila in range(5):
        for i in range(fila + 1):
            if n == 16:
                break
            pos[n] = (380 + (i - fila / 2) * 2 * RADIO, 300 + fila * 1.75 * RADIO)
            n += 1
    pos[0] = (380, 1100)
    return pos


def rombo() -> dict[int, tuple[float, float]]:
    pos, n = {}, 1
    for fila, cuantas in enumerate((1, 2, 3, 2, 1)):
        for i in range(cuantas):
            pos[n] = (380 + (i - (cuantas - 1) / 2) * 2 * RADIO, 400 - fila * 1.75 * RADIO)
            n += 1
    pos[0] = (380, 1100)
    return pos


class Simulador:
    def __init__(self):
        self.seg = SeguidorPartida()
        self.t = 0.0
        self.eventos = []

    def obs(self, pos: dict, tapados: list[tuple[float, float, float]] = (), ocultas=()):
        tapado = np.zeros(FORMA, bool)
        yy, xx = np.mgrid[0:FORMA[0], 0:FORMA[1]]
        for x, y, r in tapados:
            tapado |= (xx * ESCALA_OCUPADO - x) ** 2 + (yy * ESCALA_OCUPADO - y) ** 2 <= r * r
        bolas = [bola(n, x, y) for n, (x, y) in pos.items() if n not in ocultas]
        self.eventos += self.seg.observar(Observacion(t=self.t, bolas=bolas, tapado=tapado))
        self.t += DT

    def reposo(self, pos: dict, segundos: float = 7.0, **kw):
        for _ in range(int(segundos * OBS_HZ)):
            self.obs(pos, **kw)

    def tiro(self, antes: dict, despues: dict, pasos: int = 5):
        """Bolas rodando de su posición antes a la de después (las que desaparecen, hacia
        una tronera)."""
        for k in range(1, pasos + 1):
            f = k / (pasos + 1)
            pos = {}
            for n, (x, y) in antes.items():
                if n in despues:
                    x2, y2 = despues[n]
                else:
                    x2, y2 = (40, 40)
                    if f > 0.6:
                        continue
                pos[n] = (x + (x2 - x) * f, y + (y2 - y) * f)
            self.obs(pos)


def _tiros(sim):
    return [e for e in sim.eventos if e.tipo == "tiro"]


def test_tiro_con_bola_metida():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    d = dict(a)
    del d[3]
    d[0] = (300, 700)
    sim.tiro(a, d)
    sim.reposo(d)
    tiros = _tiros(sim)
    assert len(tiros) == 1
    assert tiros[0].metidas == [3]
    assert 0 in tiros[0].movidas


def test_brazo_encima_no_es_movimiento_ni_bola_metida():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    # Alguien apunta con el brazo sobre la bola 5: deja de verse, pero su sitio está tapado
    x5, y5 = a[5]
    sim.reposo(a, 3, tapados=[(x5, y5, 80)], ocultas={5})
    assert sim.eventos == []
    # Tiro: la blanca se mueve; el brazo sigue encima de la 5 un rato y luego se va
    d = dict(a)
    d[0] = (500, 1300)
    sim.tiro(a, d)
    sim.reposo(d, 2, tapados=[(x5, y5, 80)], ocultas={5})
    sim.reposo(d, 4)
    tiros = _tiros(sim)
    assert len(tiros) == 1
    assert tiros[0].metidas == []
    assert not tiros[0].forzado


def test_bola_tapada_todo_el_reposo_no_se_da_por_metida():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    x5, y5 = a[5]
    d = dict(a)
    d[0] = (500, 1300)
    sim.tiro(a, d)
    sim.reposo(d, 12, tapados=[(x5, y5, 80)], ocultas={5})
    tiros = _tiros(sim)
    assert len(tiros) == 1 and tiros[0].forzado
    assert tiros[0].metidas == []


def test_saque_desde_triangulo_y_partida_hasta_la_8():
    sim = Simulador()
    tri = triangulo()
    sim.reposo(tri)
    assert sim.seg.fase == "preparacion"
    tras_saque = {n: p for n, p in disperso().items() if n not in (2, 11)}
    sim.tiro(tri, tras_saque, pasos=8)
    sim.reposo(tras_saque)
    tiros = _tiros(sim)
    assert len(tiros) == 1 and tiros[0].saque
    assert tiros[0].metidas == [2, 11]
    assert sim.seg.fase == "juego"
    # Se mete la 8: fin de partida; después se recogen bolas a mano y no cuenta
    sin8 = {n: p for n, p in tras_saque.items() if n != 8}
    sim.tiro(tras_saque, sin8)
    sim.reposo(sin8)
    assert _tiros(sim)[-1].metidas == [8]
    assert sim.seg.fase == "fin"
    recogidas = {n: p for n, p in sin8.items() if n in (0, 1, 4)}
    sim.tiro(sin8, recogidas)
    sim.reposo(recogidas)
    assert len(_tiros(sim)) == 2
    # Nuevo triángulo
    sim.tiro(recogidas, tri)
    sim.reposo(tri)
    assert sim.eventos[-1].tipo == "nueva_partida"
    assert sim.seg.fase == "preparacion"


def test_bola_movida_a_mano_sin_blanca_es_ajuste():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    d = dict(a)
    d[6] = (a[6][0] + 60, a[6][1])
    sim.tiro(a, d)
    sim.reposo(d)
    assert [e.tipo for e in sim.eventos] == ["ajuste"]


def test_muchas_metidas_de_golpe_es_dudoso_y_no_se_aplica():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    d = {n: p for n, p in a.items() if n not in (1, 2, 3, 4, 5)}
    d[0] = (300, 700)
    sim.tiro(a, d)
    sim.reposo(d)
    assert [e.tipo for e in sim.eventos] == ["dudoso"]
    assert {1, 2, 3, 4, 5} <= sim.seg.en_juego


def test_la_8_que_vuelve_a_verse_reanuda_la_partida():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    sin8 = {n: p for n, p in a.items() if n != 8}
    sin8[0] = (300, 700)
    sim.tiro(a, sin8)
    sim.reposo(sin8)
    assert sim.seg.fase == "fin"
    con8 = dict(sin8)
    con8[8] = a[8]
    con8[0] = (500, 900)
    sim.tiro(sin8, con8)
    sim.reposo(con8)
    assert sim.eventos[-1].tipo == "reanudada"
    assert sim.seg.fase == "juego" and 8 in sim.seg.en_juego


def test_saque_con_demasiadas_metidas_es_preparacion():
    sim = Simulador()
    tri = triangulo()
    sim.reposo(tri)
    pocas = {n: p for n, p in disperso().items() if n in (0, 1, 2, 3, 4, 5)}
    sim.tiro(tri, pocas, pasos=8)
    sim.reposo(pocas)
    assert sim.eventos[-1].tipo == "preparacion"
    assert sim.seg.fase == "preparacion"


def test_triangulo_recolocado_a_mano_no_es_saque():
    sim = Simulador()
    tri = triangulo()
    sim.reposo(tri)
    # Se sacan cuatro bolas del triángulo y la blanca sigue en su sitio
    tocado = dict(tri)
    for i, n in enumerate((5, 15, 9, 3)):
        tocado[n] = (120 + 150 * i, 1200)
    sim.tiro(tri, tocado, pasos=6)
    sim.reposo(tocado)
    assert not _tiros(sim)
    assert sim.seg.fase == "preparacion"


def test_camara_encendida_mientras_se_monta():
    """29-12-2026: al arrancar solo se veía la blanca; el triángulo que venía después no se
    declaraba y la partida entera se perdía."""
    for listas, sueltas in ((triangulo(), range(16)), (rombo(), range(10))):
        sim = Simulador()
        sim.reposo({0: listas[0]}, 3)
        sim.reposo(listas)
        assert sim.seg.fase == "preparacion"
        mesa = {n: p for n, p in disperso().items() if n in sueltas}
        sim.tiro(listas, mesa)
        sim.reposo(mesa)
        [saque] = _tiros(sim)
        assert saque.saque and saque.metidas == []


def test_saque_flojo_que_apenas_abre_el_triangulo():
    sim = Simulador()
    tri = triangulo()
    sim.reposo(tri)
    abierto = dict(tri) | {0: (380, 700), 11: (250, 600), 15: (520, 600), 14: (430, 560), 12: (330, 640)}
    sim.tiro(tri, abierto)
    sim.reposo(abierto)
    [saque] = _tiros(sim)
    assert saque.saque and saque.metidas == []


def test_blanca_dentro_y_colocada_a_mano():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    sin_blanca = {n: p for n, p in a.items() if n != 0}
    sim.tiro(a, sin_blanca)
    sim.reposo(sin_blanca)
    assert _tiros(sim)[-1].metidas == [0]
    # La mano coloca la blanca: aparece bajo un tapado, sin movimiento de bolas
    colocada = dict(sin_blanca)
    colocada[0] = (380, 1200)
    sim.reposo(colocada, 1, tapados=[(380, 1200, 70)], ocultas={0})
    sim.reposo(colocada)
    assert sim.eventos[-1].tipo == "colocacion"
    assert len(_tiros(sim)) == 1


def test_triangulo_montado_a_mano_tras_fin_es_nueva_partida():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    sin8 = {n: p for n, p in a.items() if n != 8}
    sim.tiro(a, sin8)
    sim.reposo(sin8)
    assert sim.seg.fase == "fin"
    # Se recogen las bolas a mano (tapadas) y se monta el triángulo bola a bola
    vacia = {}
    sim.reposo(vacia, 1, tapados=[(380, 700, 900)])
    sim.reposo(vacia, 3)
    tri = triangulo()
    puestas = {}
    for n, p in tri.items():
        puestas[n] = p
        sim.reposo(dict(puestas), 0.4, tapados=[(p[0], p[1], 60)], ocultas={n})
    sim.reposo(tri)
    assert any(e.tipo == "nueva_partida" for e in sim.eventos)
    assert sim.seg.fase == "preparacion"


def test_bola_perdida_al_cerrar_se_corrige_al_confirmar():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    d = dict(a)
    d[0] = (300, 700)
    d[5] = (a[5][0] + 80, a[5][1] + 40)
    sim.tiro(a, d)
    # La 5 rodó pero no se detecta durante unos segundos (sin nada encima), luego sí
    sim.reposo(d, 4, ocultas={5})
    sim.reposo(d, 6)
    tiros = _tiros(sim)
    assert len(tiros) == 1
    assert tiros[0].metidas == [] and tiros[0].corregidas == [5]
    assert 5 in sim.seg.en_juego


def test_tiros_seguidos_se_confirman_con_el_siguiente():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    b = {n: p for n, p in a.items() if n != 3}
    b[0] = (300, 700)
    sim.tiro(a, b)
    sim.reposo(b, 3.6)          # cierra el tiro pero no da tiempo a confirmarlo en reposo
    c = {n: p for n, p in b.items() if n != 6}
    c[0] = (500, 1000)
    sim.tiro(b, c)
    sim.reposo(c)
    tiros = _tiros(sim)
    assert [t.metidas for t in tiros] == [[3], [6]]


def test_temblor_de_imagen_no_funde_tiros():
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    b = {n: p for n, p in a.items() if n != 3}
    b[0] = (300, 700)
    sim.tiro(a, b)
    movida = {n: (x + 3, y + 9) for n, (x, y) in b.items()}
    # Reposo con la imagen temblando un instante cada 1,2 s (estabilización del móvil)
    for _ in range(4):
        sim.reposo(b, 1.0)
        sim.obs(movida)
    c = {n: p for n, p in b.items() if n != 6}
    c[0] = (500, 1000)
    sim.tiro(b, c)
    sim.reposo(c)
    assert [t.metidas for t in _tiros(sim)] == [[3], [6]]


def test_saque_tras_peloteo_sin_8_se_reconoce():
    """Peloteo previo con pocas bolas (todas metidas, sin 8): el triángulo se monta cuando
    solo la blanca está "en juego" y el saque debe reconocerse igualmente (caso real 27-12)."""
    sim = Simulador()
    a = {n: p for n, p in disperso().items() if n in (0, 3, 5, 7)}
    sim.reposo(a)
    for n in (3, 5, 7):
        d = {k: p for k, p in a.items() if k != n}
        d[0] = (a[0][0] + 40, a[0][1] + 60)
        sim.tiro(a, d)
        sim.reposo(d)
        a = d
    assert sim.seg.fase == "juego"
    sim.reposo({}, 1, tapados=[(380, 700, 900)])
    sim.reposo({}, 3)
    tri = triangulo()
    sim.reposo(tri)
    assert sim.seg.fase == "preparacion"
    tras_saque = {n: p for n, p in disperso().items() if n != 11}
    sim.tiro(tri, tras_saque, pasos=8)
    sim.reposo(tras_saque)
    saques = [e for e in _tiros(sim) if e.saque]
    assert len(saques) == 1 and saques[0].metidas == [11]
    assert sim.seg.fase == "juego"


def test_blanca_recolocada_varias_veces_antes_de_tirar_no_es_tiro():
    """Bola en mano: se coloca, se arrepiente, la coge y la pone en otro sitio (27-12)."""
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    sin = {n: p for n, p in a.items() if n != 0}
    sim.tiro(a, sin)
    sim.reposo(sin)
    assert [e.metidas for e in _tiros(sim)] == [[0]]
    for x, y in ((180, 1000), (420, 640), (200, 640)):
        puesta = {**sin, 0: (x, y)}
        sim.reposo(sin, 1, tapados=[(x, y, 70)])
        sim.reposo(puesta, 5)
        sim.reposo(sin, 1, tapados=[(x, y, 70)])
        sim.reposo(sin, 3)
    sim.reposo(puesta, 5)
    assert len(_tiros(sim)) == 1
    d = {n: p for n, p in puesta.items() if n != 6}
    d[0] = (500, 1300)
    sim.tiro(puesta, d)
    sim.reposo(d)
    assert [e.metidas for e in _tiros(sim)] == [[0], [6]]


def test_bolas_apartadas_sin_blanca_en_la_mesa_no_es_tiro():
    """Blanca dentro en el saque y se apartan bolas a mano para quitar la plantilla."""
    sim = Simulador()
    a = {n: p for n, p in disperso().items() if n != 0}
    sim.reposo(a)
    d = {n: p for n, p in a.items() if n != 5}
    d[2] = (a[2][0] + 70, a[2][1] + 60)
    sim.tiro(a, d)
    sim.reposo(d)
    assert _tiros(sim) == []
    assert 5 in sim.seg.en_juego


def test_bola_quieta_que_cambia_de_numero_no_es_una_metida_que_vuelve():
    """Al confirmar, una bola dudosa pasa de ser la 14 a parecer la 13 (la metida)."""
    from tiros import EstadoMesa, Evento
    seg = SeguidorPartida()
    antes = EstadoMesa(t=0, bolas={0: (100, 100), 13: (300, 300), 14: (400, 700)})
    despues = EstadoMesa(t=5, bolas={0: (500, 900), 14: (270, 420)})
    seg._por_confirmar = Evento("tiro", 1, 5, metidas=[13], movidas=[0, 14], aparecidas=[], antes=antes, despues=despues)
    conf = EstadoMesa(t=8, bolas={0: (500, 900), 13: (271, 420)})
    assert seg._resolver(conf, misma_quietud=True)[0].metidas == [13]


def test_bola_dada_por_metida_por_error_recupera_su_numero():
    """La 5 consta como metida pero está en la mesa: no puede acabar numerada como otra."""
    sim = Simulador()
    a = disperso()
    sim.reposo(a)
    sim.seg.en_juego -= {5, 6}
    d = {n: p for n, p in a.items() if n != 6}     # la 6 sí entró
    d[0] = (300, 700)
    sim.tiro(a, d)
    sim.reposo(d)
    assert sim.seg.estado.numeros == set(range(16)) - {6}
    assert 5 in sim.seg.en_juego and 6 not in sim.seg.en_juego


def test_destello_blanco_en_la_mano_no_cuenta_como_blanca():
    """Con la blanca fuera, un reflejo de una lectura mientras se apartan bolas."""
    sim = Simulador()
    a = {n: p for n, p in disperso().items() if n != 0}
    sim.reposo(a)
    d = {n: p for n, p in a.items() if n != 5}
    d[2] = (a[2][0] + 70, a[2][1] + 60)
    sim.tiro(a, {**d, 0: (300, 900)}, pasos=1)
    sim.tiro(a, d)
    sim.reposo(d)
    assert _tiros(sim) == []


def test_taco_encima_de_la_blanca_no_es_blanca_dentro():
    """Al apuntar, el taco pasa sobre la blanca: parpadea, deja de reconocerse y vuelve a
    verse en su sitio con el brazo al lado. El tiro sale antes de 2 s (partida 104, tiro 3)."""
    for tapada, visible in itertools.product((0.6, 1.6, 2.6, 5.0), (1.0, 1.4, 1.8, 2.4, 5.0)):
        sim = Simulador()
        a = disperso()
        sim.reposo(a)
        x, y = a[0]
        brazo = [(x + 75, y, 45)]                     # cerca de la blanca, sin taparla
        for oculta in (True, False, True, False):
            sim.obs(a, tapados=brazo, ocultas={0} if oculta else ())
        sim.reposo(a, tapada, tapados=brazo, ocultas={0})
        for oculta in (False, True):
            sim.obs(a, tapados=brazo, ocultas={0} if oculta else ())
        sim.reposo(a, visible, tapados=brazo)
        d = {n: p for n, p in a.items() if n != 2}
        d[0] = (300, 700)
        sim.tiro(a, d)
        sim.reposo(d)
        assert [e.metidas for e in _tiros(sim)] == [[2]], (tapada, visible)


def test_rozar_la_blanca_no_es_un_tiro_pero_fallar_si():
    """La blanca empujada 1 cm con la mano o el taco (27-12) frente a un tiro que no toca nada."""
    for dx, tiros in ((11, 0), (200, 1)):
        sim = Simulador()
        a = disperso()
        sim.reposo(a)
        x, y = a[0]
        d = {**a, 0: (x + dx, y + dx)}
        sim.tiro(a, d, pasos=2)
        sim.reposo(d)
        assert len(_tiros(sim)) == tiros, dx


# -- bola 9 ------------------------------------------------------------------------------

def test_montajes():
    giro = np.array([[0.94, -0.342], [0.342, 0.94]])          # 20 grados
    r = np.array([p for n, p in rombo().items()])
    assert montaje([tuple(p) for p in r]) == "bola9"
    assert montaje([tuple(p) for p in (r - 380) @ giro + 380]) == "bola9"
    t = triangulo()
    assert montaje(list(t.values())) == "bola8"
    # Triángulo a medio montar con nueve bolas, y nueve bolas sueltas
    assert montaje([t[n] for n in range(1, 10)]) is None
    assert montaje([p for n, p in disperso().items() if n < 9]) is None


def test_una_mano_al_apuntar_no_deshace_el_montaje():
    """29-12-2026: al apuntar para sacar, la mano parecía cinco bolas más y se tapaban dos del
    rombo. El saque dejaba de serlo y se perdía la partida entera."""
    assert montaje(list(rombo().values()) + [(500 + 38 * k, 1300) for k in range(6)]) == "bola9"
    sim = Simulador()
    sim.reposo(rombo())
    tocado = {n: p for n, p in rombo().items() if n not in (4, 9)}
    sim.reposo(tocado)
    mesa = {n: p for n, p in disperso().items() if n <= 9}
    sim.tiro(tocado, mesa)
    sim.reposo(mesa)
    [saque] = _tiros(sim)
    assert saque.saque and saque.metidas == []


def _bola9() -> tuple[Simulador, dict]:
    sim = Simulador()
    sim.reposo(rombo())
    mesa = {n: p for n, p in disperso().items() if n <= 9 and n != 6}
    sim.tiro(rombo(), mesa)
    sim.reposo(mesa)
    return sim, mesa


def test_bola_9_del_saque_a_la_9():
    sim, mesa = _bola9()
    [saque] = _tiros(sim)
    assert saque.saque and saque.metidas == [6] and saque.modalidad == "bola9" and sim.seg.final == 9
    sin_8 = {n: p for n, p in mesa.items() if n != 8} | {0: (300, 1300)}
    sim.tiro(mesa, sin_8)
    sim.reposo(sin_8)
    assert _tiros(sim)[-1].metidas == [8] and sim.seg.fase == "juego"     # la 8 es una más
    sin_9 = {n: p for n, p in sin_8.items() if n != 9} | {0: (500, 1200)}
    sim.tiro(sin_8, sin_9)
    sim.reposo(sin_9)
    ultimo = _tiros(sim)[-1]
    assert ultimo.metidas == [9] and ultimo.acaba and sim.seg.fase == "fin"


def _meter_la_9(con: set[int]):
    sim, mesa = _bola9()
    sin = {n: p for n, p in mesa.items() if n not in con | {9}} | ({} if 0 in con else {0: (300, 1300)})
    sim.tiro(mesa, sin)
    sim.reposo(sin)
    return sim, sin


def test_la_9_con_la_blanca_vuelve_a_la_mesa_y_se_sigue():
    sim, mesa = _meter_la_9({0})
    ev = _tiros(sim)[-1]
    assert ev.metidas == [0, 9] and not ev.acaba and sim.seg.fase == "juego"
    n = len(_tiros(sim))
    con_9 = mesa | {9: (380, 367)}
    sim.reposo(con_9)
    con_9[0] = (500, 1100)
    sim.reposo(con_9)
    assert len(_tiros(sim)) == n and sim.seg.estado.numeros == set(con_9)   # colocarlas no es tirar
    sin_1 = {k: p for k, p in con_9.items() if k != 1} | {0: (250, 900)}
    sim.tiro(con_9, sin_1)
    sim.reposo(sin_1)
    assert _tiros(sim)[-1].metidas == [1]


def test_la_9_con_una_falta_que_solo_sabe_la_app():
    sim, mesa = _meter_la_9(set())
    assert sim.seg.fase == "fin"
    sim.seg.sigue()
    con_9 = mesa | {9: (380, 367)}
    sim.reposo(con_9)
    otra = con_9 | {0: (560, 700)}
    sim.tiro(con_9, otra)
    sim.reposo(otra)
    assert _tiros(sim)[-1].metidas == [] and _tiros(sim)[-1].movidas == [0]


def test_seguir_una_de_bola_9_ya_empezada():
    sim = Simulador()
    sim.seg.jugar_a("bola9")
    mesa = {n: p for n, p in disperso().items() if n in (0, 7, 8, 9)}
    sim.reposo(mesa)
    sin_8 = {n: p for n, p in mesa.items() if n != 8} | {0: (300, 1300)}
    sim.tiro(mesa, sin_8)
    sim.reposo(sin_8)
    assert _tiros(sim)[-1].metidas == [8] and sim.seg.fase == "juego"
