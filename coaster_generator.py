"""
Конструктор подстаканника для лазерной резки (один слой, как шаблон на cuttle.xyz).

Запуск:  python coaster_generator.py
Нужен только Python 3 с tkinter (стандартная библиотека).

Чёрное - вырезается и выпадает, красная линия - внешний рез.

Как собрать свой узор:
  1. Выберите элемент (круг, лепесток, капля, ромб, прорезь, звезда, квадрат, дуга),
     размер, толщину и ориентацию.
  2. Выберите симметрию (сколько повторов по кругу) и при желании зеркальность.
  3. Кликайте по подстаканнику - элемент появится сразу со всеми симметричными копиями.
     Зелёный контур - можно ставить, красный - мешает край или соседний вырез.
  4. Правая кнопка мыши удаляет элемент (вместе с симметричными), колесо меняет размер.
  Можно начать со случайного узора или готового шаблона и доработать его вручную.

Для станка: размеры в мм, компенсация ширины реза, проверка перемычек,
раскладка нескольких штук по листу, порядок резки (сначала отверстия,
потом контур), экспорт SVG и DXF.
"""
import math
import random
import time
from functools import lru_cache
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter import font as tkfont

TAU = 2 * math.pi
MARGIN = 5            # поле от края листа, мм
GAP = 4               # расстояние между деталями на листе, мм

# ---- Настройки резки (меняйте под свой станок) ----
KERF = 0.1            # ширина реза лазера, мм
EDGE = 4.5            # ширина цельного ободка по краю, мм
BRIDGE = 2.5          # минимальная перемычка между вырезами, мм (для бумаги можно 2.0, для фанеры 2.5-3)
SHEET = "A3 (420 x 297 мм)"   # лист материала (см. SHEETS)
USABLE_REF = 36.0     # эталонный радиус розетки (шаблоны масштабируются под размер)

SHEETS = {
    "A4 (297 x 210 мм)": (297, 210),
    "A3 (420 x 297 мм)": (420, 297),
    "Станок 600 x 400 мм": (600, 400),
    "Квадрат 300 x 300 мм": (300, 300),
}
PERIMETERS = ["Круг", "Скруглённый квадрат", "Шестиугольник", "Фестоны", "Цветок"]
PERIM_MIN = [1.0, 1.0, 0.866, 0.92, 0.76]      # наименьший радиус формы (доля от R)

# Элементы розетки и их пропорции (ширина / длина)
ELEMENTS = ["Лепесток", "Овал", "Ромб", "Капля", "Круг", "Прорезь"]
ASPECT = [0.42, 0.55, 0.50, 0.48, 1.0, 0.32]
COUNT_STEPS = [24, 20, 16, 12, 10, 8, 6, 4]
RING_GAP = BRIDGE + 0.3

# Шаблоны: (название, ядро, дуги по краю [(штук, ширина в долях R[, амплитуда волны])], форма края)
#   ("L", вариант, шаг в долях R, скругление, сдвиг)  - решётка ячеек
#   ("R", радиус центра, [(элемент, штук, размер, сдвиг)]) - розетка
#   ("V", симметрия, размер ячейки, зерно, центр)      - ячейки Вороного (кристалл / витраж)
#   ("F", число ячеек)                                 - "подсолнух" (золотой угол)
#   ("T", плитка в долях R, вариант, ширина)           - дуги Труше
#   ("H", шаг в долях R, вариант)                      - гексагональная сетка
#   ("S", рукавов, ширина в долях R)                   - спираль-вихрь
#   ("B", симметрия, элемент, ориентация, зерно, макс. размер, мин. размер) - россыпь (пена, звёзды, листья)
#   ("K", тип 0/1/2, a, b, c, ширина)                  - спирограф / роза / Лиссажу из дуг
#   ("N", симметрия, угол листьев, листьев)            - венок из папоротников
#   ("A", сторона в долях R, вариант)                  - треугольная мозаика
#   ("G", шаг в долях R, режим, вариант)               - полутон (точки меняют размер)
TEMPLATES = [
    ("Решётка",     ("L", 0, 0.17, 0.30, 0), [(12, 0.10)], 0),
    ("Шашки",       ("L", 1, 0.15, 0.30, 1), [], 3),
    ("Ромбы",       ("L", 2, 0.20, 0.20, 0), [(14, 0.09)], 0),
    ("Точки",       ("L", 3, 0.14, 1.00, 0), [(16, 0.07), (24, 0.06)], 0),
    ("Крест",       ("L", 0, 0.22, 0.40, 1), [(10, 0.10)], 1),
    ("Мозаика",     ("L", 1, 0.19, 0.50, 0), [(8, 0.11)], 2),
    ("Ромашка",     ("R", 4.5, [(0, 10, 7.5, 0), (1, 20, 4.0, 1)]), [], 0),
    ("Лотос",       ("R", 4.0, [(0, 8, 8.0, 0), (0, 8, 5.5, 1)]), [(16, 0.07)], 4),
    ("Звезда",      ("R", 0.0, [(2, 8, 8.0, 0), (2, 16, 5.5, 1)]), [], 2),
    ("Мандала",     ("R", 3.0, [(1, 6, 5.0, 0), (0, 12, 6.0, 1)]), [(18, 0.07)], 0),
    ("Капли",       ("R", 4.0, [(3, 8, 7.0, 0), (3, 16, 5.0, 1)]), [], 0),
    ("Лучи",        ("R", 3.5, [(5, 8, 8.0, 0), (5, 16, 5.0, 1)]), [(20, 0.06)], 1),
    ("Кристалл",    ("V", 6, 0.34, 3, True), [], 2),
    ("Витраж",      ("V", 8, 0.28, 5, False), [(16, 0.07)], 0),
    ("Снежинка",    ("V", 6, 0.26, 12, True), [(18, 0.06)], 3),
    ("Кружево",     ("V", 4, 0.24, 21, False), [(20, 0.06)], 1),
    ("Пентакристалл", ("V", 5, 0.30, 7, True), [(10, 0.09)], 4),
    ("Подсолнух",   ("F", 90), [], 0),
    ("Улитка",      ("F", 55), [(14, 0.08)], 3),
    ("Круги из дуг", ("T", 0.30, 0, 0.22), [], 0),
    ("Вихрь дуг",   ("T", 0.26, 1, 0.20), [(16, 0.07)], 1),
    ("Пчелиный рой", ("H", 0.18, 0), [], 2),
    ("Мягкие соты", ("H", 0.20, 1), [(12, 0.09)], 4),
    ("Бусины",      ("H", 0.16, 2), [(18, 0.06)], 0),
    ("Вихрь",       ("S", 3, 0.08), [], 0),
    ("Спираль",     ("S", 5, 0.07), [(20, 0.05)], 3),
    ("Прибой",      ("R", 5.0, [(0, 8, 6.0, 0)]), [(18, 0.07, 0.03), (18, 0.07, 0.03), (18, 0.07, 0.03)], 0),
    ("Волны",       ("R", 4.0, [(1, 10, 7.0, 0)]), [(14, 0.08, 0.035), (14, 0.08, 0.035)], 4),
    ("Пена",        ("B", 6, 0, 0, 4, 0.16, 1.8), [], 0),
    ("Пузырьки",    ("B", 1, 0, 0, 8, 0.15, 1.7), [(18, 0.06)], 0),
    ("Созвездия",   ("B", 6, 2, 0, 3, 0.17, 2.2), [], 0),
    ("Звёздочки",   ("B", 4, 1, 0, 11, 0.15, 2.0), [(16, 0.06)], 1),
    ("Одуванчик",   ("B", 5, 4, 1, 6, 0.18, 2.4), [], 0),
    ("Листопад",    ("B", 1, 4, 0, 17, 0.17, 2.4), [], 4),
    ("Вихрь лепестков", ("B", 6, 4, 2, 13, 0.19, 2.4), [], 0),
    ("Осколки",     ("B", 8, 5, 0, 2, 0.16, 2.2), [(20, 0.05)], 2),
    ("Орбиты",      ("K", 0, 9, 4, 1.3, 0.04), [(18, 0.05)], 0),
    ("Роза ветров", ("K", 1, 7, 3, 0, 0.04), [], 0),
    ("Лепестковая роза", ("K", 1, 5, 2, 0, 0.04), [], 3),
    ("Лиссажу",     ("K", 2, 3, 2, 0.5, 0.04), [(16, 0.05)], 0),
    ("Лента",       ("K", 2, 5, 4, 0.4, 0.04), [], 1),
    ("Папоротник",  ("N", 3, 55, 3), [], 0),
    ("Венок",       ("N", 4, 50, 3), [(24, 0.05)], 0),
    ("Ёлочки",      ("N", 3, 62, 4), [], 2),
    ("Грани",       ("A", 0.26, 0), [], 2),
    ("Пирамиды",    ("A", 0.24, 1), [(14, 0.07)], 0),
    ("Полутон",     ("G", 0.15, 0, 0), [], 0),
    ("Эхо",         ("G", 0.16, 2, 0), [(20, 0.05)], 0),
    ("Вихрь точек", ("G", 0.15, 3, 0), [], 0),
    ("Ромбики",     ("G", 0.15, 1, 1), [], 1),
    ("Солнце",      ("R", 5.0, [(5, 16, 9.0, 0), (4, 16, 2.5, 0)]), [], 0),
    ("Корона",      ("R", 3.0, [(2, 6, 7.0, 0), (0, 12, 5.0, 1), (4, 24, 2.0, 0)]), [], 4),
    ("Хризантема",  ("R", 3.0, [(0, 16, 9.0, 0), (0, 16, 6.0, 1)]), [], 0),
]
DEFAULT_ARCS = [(12, 0.09), (18, 0.07), (24, 0.06), (30, 0.05)]


# ====================== Геометрия ======================

def perimeter_radius(shape, t):
    """Относительный радиус формы края для угла t."""
    if shape == 0:
        return 1.0
    if shape == 1:
        return 1 / (abs(math.cos(t)) ** 4 + abs(math.sin(t)) ** 4) ** 0.25
    if shape == 2:
        sector = TAU / 6
        return math.cos(math.pi / 6) / math.cos((t % sector) - sector / 2)
    if shape == 3:
        return 0.92 + 0.08 * abs(math.cos(8 * t))
    return 0.88 + 0.12 * math.cos(8 * t)


def outline(shape, size, delta=0.0, n=360):
    """Внешний контур детали: список точек (x, y) в мм вокруг центра."""
    R = size / 2
    pts = []
    for i in range(n):
        a = TAU * i / n
        r = R * perimeter_radius(shape, a) + delta
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


def rounded_rect(a, rc, n=6):
    """Квадрат со стороной a и скруглёнными углами радиуса rc."""
    h = a / 2
    rc = max(0.01, min(rc, h - 0.01))
    pts = []
    for cx, cy, a0 in ((h - rc, h - rc, 0), (rc - h, h - rc, 90), (rc - h, rc - h, 180), (h - rc, rc - h, 270)):
        for k in range(n + 1):
            t = math.radians(a0 + 90 * k / n)
            pts.append((cx + rc * math.cos(t), cy + rc * math.sin(t)))
    return pts


def circle_poly(d, n=28):
    return [(d / 2 * math.cos(TAU * i / n), d / 2 * math.sin(TAU * i / n)) for i in range(n)]


def rotate(pts, ang):
    c, s = math.cos(ang), math.sin(ang)
    return [(x * c - y * s, x * s + y * c) for x, y in pts]


def shift(pts, dx, dy):
    return [(x + dx, y + dy) for x, y in pts]


def lattice_holes(variant, pitch, rnd, offset, rho):
    """Решётка ячеек (как на сайте): варианты - квадраты, шашки, ромбы, круги.
    В вырез идут только ячейки, целиком лежащие внутри круга радиуса rho."""
    s = pitch - BRIDGE
    if s < 2.5:
        return []
    holes, half = [], int(rho / pitch) + 2
    for i in range(-half, half + 1):
        for j in range(-half, half + 1):
            cx, cy = (i + 0.5 * offset) * pitch, (j + 0.5 * offset) * pitch
            if variant == 3 or (variant == 1 and (i + j) % 2):
                base = circle_poly(s if variant == 3 else s * 0.75)
            elif variant == 2:
                a = s / math.sqrt(2)
                base = rotate(rounded_rect(a, rnd * a / 2), math.pi / 4)
            else:
                base = rounded_rect(s, rnd * s / 2)
            pts = shift(base, cx, cy)
            if max(math.hypot(x, y) for x, y in pts) <= rho:
                holes.append(pts)
    return holes


def hole_shape(kind, a, b, n=32):
    """Элемент розетки в локальных координатах: x - вдоль радиуса, y - поперёк."""
    top = []
    for i in range(n + 1):
        u = i / n
        x = a * (2 * u - 1)
        if kind == 0:
            w = b * math.sin(math.pi * u) ** 0.85
        elif kind == 2:
            w = b * (1 - abs(2 * u - 1))
        elif kind == 3:
            w = b * math.sin(math.pi * u ** 0.62)
        elif kind == 5:
            flat = max(0.0, a - b)
            w = b if abs(x) <= flat else math.sqrt(max(0.0, b * b - (abs(x) - flat) ** 2))
        else:
            w = b * math.sqrt(max(0.0, 1 - (2 * u - 1) ** 2))
        top.append((x, w))
    return top + [(x, -w) for x, w in reversed(top[1:-1])]


def place(poly, r, theta):
    c, s = math.cos(theta), math.sin(theta)
    return [(r * c + x * c - y * s, r * s + x * s + y * c) for x, y in poly]


def fit_ring(kind, n, a, r, b):
    """Уменьшает ширину b, пока соседние элементы не окажутся дальше RING_GAP."""
    for _ in range(25):
        if b < 1.2:
            return None
        if n == 1:
            return b
        h0 = place(hole_shape(kind, a, b, 40), r, 0)
        h1 = place(hole_shape(kind, a, b, 40), r, TAU / n)
        if min(math.hypot(p[0] - q[0], p[1] - q[1]) for p in h0 for q in h1) >= RING_GAP:
            return b
        b *= 0.92
    return None


@lru_cache(maxsize=256)
def layout_rosette(center, rings, rho, scale):
    """Кольца розетки внутри круга радиуса rho. Лишние элементы убираются автоматически."""
    s = rho / USABLE_REF * scale
    out, cursor, c = [], 4.0 * s, center * s
    if c >= 1.5:
        out.append({"kind": 4, "n": 1, "r": 0.0, "a": c, "b": c, "off": 0})
        cursor = c + RING_GAP
    for kind, n, a, off in rings:
        a *= s
        for nn in [n] + [x for x in COUNT_STEPS if x < n]:
            if kind == 4:
                a2 = a
                while a2 >= 1.5 and fit_ring(4, nn, a2, cursor + a2, a2) != a2:
                    a2 *= 0.92
                r, b, a_use, ok = cursor + a2, a2, a2, a2 >= 1.5
            else:
                r, a_use = cursor + a, a
                b = fit_ring(kind, nn, a, r, a * ASPECT[kind])
                ok = b is not None
            if ok and r + a_use <= rho:
                out.append({"kind": kind, "n": nn, "r": r, "a": a_use, "b": b, "off": off})
                cursor = r + a_use + RING_GAP
                break
    return out


def rosette_holes(center, rings, rho, scale):
    holes = []
    for ring in layout_rosette(round(center, 2), tuple(tuple(r) for r in rings), round(rho, 2), round(scale, 2)):
        base = hole_shape(ring["kind"], ring["a"], ring["b"])
        for i in range(ring["n"]):
            th = (ring["off"] * 0.5 + i) * TAU / ring["n"]
            holes.append(place(base, ring["r"], th))
    return holes


def offset_poly(poly, d):
    """Сдвигает контур по нормали на d мм (d < 0 - внутрь у отверстия, для компенсации реза)."""
    area = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly)))
    sign = 1 if area > 0 else -1
    out, n = [], len(poly)
    for i in range(n):
        px, py = poly[i - 1]
        qx, qy = poly[(i + 1) % n]
        tx, ty = qx - px, qy - py
        L = math.hypot(tx, ty) or 1.0
        nx, ny = sign * ty / L, -sign * tx / L        # наружная нормаль
        out.append((poly[i][0] + nx * d, poly[i][1] + ny * d))
    return out



# ---------- Новые семейства узоров ----------

def capsule(points, w, cap=8):
    """Вырез-"капсула" шириной w вдоль ломаной points: параллельные стороны и круглые концы."""
    h, n = w / 2, len(points)
    left, right, angs = [], [], []
    for k in range(n):
        a, b = points[max(k - 1, 0)], points[min(k + 1, n - 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        L = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / L, tx / L
        left.append((points[k][0] + nx * h, points[k][1] + ny * h))
        right.append((points[k][0] - nx * h, points[k][1] - ny * h))
        angs.append(math.atan2(ny, nx))
    ex, ey = points[-1]
    end = [(ex + h * math.cos(angs[-1] - math.pi * i / cap), ey + h * math.sin(angs[-1] - math.pi * i / cap))
           for i in range(1, cap)]
    sx, sy = points[0]
    start = [(sx + h * math.cos(angs[0] + math.pi - math.pi * i / cap),
              sy + h * math.sin(angs[0] + math.pi - math.pi * i / cap)) for i in range(1, cap)]
    return left + end + right[::-1] + start


def ring_dashes(rc, w, n, amp, m, rot):
    """Кольцо из n дуг-капсул шириной w. Осевая линия: r = rc + amp*sin(m*угол) (amp > 0 - волны)."""
    while n >= 3:
        delta = (BRIDGE + w + 0.3) / rc               # угловой зазор между концами соседних дуг
        span = TAU / n - delta
        if span * rc >= 0.8 * w:
            break
        n -= 1
    else:
        return [], 0
    holes = []
    for k in range(n):
        t0 = rot + k * TAU / n + delta / 2
        steps = max(8, int(span * rc / 1.0))
        pts = []
        for i in range(steps + 1):
            a = t0 + span * i / steps
            r = rc + amp * math.sin(m * a)
            pts.append((r * math.cos(a), r * math.sin(a)))
        holes.append(capsule(pts, w))
    return holes, n


def chaikin(poly, it=2):
    """Скругляет углы многоугольника (срезает углы)."""
    for _ in range(it):
        out, n = [], len(poly)
        for i in range(n):
            p, q = poly[i], poly[(i + 1) % n]
            out.append((0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]))
            out.append((0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1]))
        poly = out
    return poly


def poly_area(poly):
    return sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly))) / 2


def clip_halfplane(poly, nx, ny, c):
    """Оставляет часть многоугольника, где nx*x + ny*y >= c."""
    out = []
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        fp, fq = nx * p[0] + ny * p[1] - c, nx * q[0] + ny * q[1] - c
        if fp >= 0:
            out.append(p)
        if (fp >= 0) != (fq >= 0):
            t = fp / (fp - fq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def voronoi_cells(seeds, rho, inset):
    """Ячейки Вороного внутри круга радиуса rho; каждая граница сдвинута на inset (получается перемычка)."""
    base = [(rho * math.cos(TAU * i / 48), rho * math.sin(TAU * i / 48)) for i in range(48)]
    cells = []
    for i, (sx, sy) in enumerate(seeds):
        poly = base
        for j, (tx, ty) in enumerate(seeds):
            if i == j:
                continue
            dx, dy = sx - tx, sy - ty
            d = math.hypot(dx, dy)
            ux, uy = dx / d, dy / d
            poly = clip_halfplane(poly, ux, uy, ux * (sx + tx) / 2 + uy * (sy + ty) / 2 + inset)
            if len(poly) < 3:
                break
        cells.append(poly if len(poly) >= 3 else [])
    return cells


def centroid(poly):
    a = poly_area(poly)
    if abs(a) < 1e-6:
        return None
    cx = cy = 0.0
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        cr = p[0] * q[1] - q[0] * p[1]
        cx += (p[0] + q[0]) * cr
        cy += (p[1] + q[1]) * cr
    return cx / (6 * a), cy / (6 * a)


def symmetric_seeds(n_fold, dmin, rho, seed, center):
    """Случайные точки с симметрией n-го порядка и зеркалом (как у снежинки / мандалы)."""
    rnd = random.Random(seed)
    pts = [(0.0, 0.0)] if center else []
    sector = TAU / n_fold
    for _ in range(700):
        r, th = rho * math.sqrt(rnd.uniform(0, 1)), rnd.uniform(0, sector / 2)
        cand = []
        for k in range(n_fold):
            for sg in (1, -1):
                q = (r * math.cos(k * sector + sg * th), r * math.sin(k * sector + sg * th))
                if all(math.hypot(q[0] - c[0], q[1] - c[1]) > 1e-6 for c in cand):
                    cand.append(q)
        near = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]) < dmin
        if any(near(a, b) for i, a in enumerate(cand) for b in cand[i + 1:]) or \
                any(near(a, b) for a in cand for b in pts):
            continue
        pts += cand
    return pts


def fibonacci_seeds(count, rho):
    """Точки по спирали "подсолнуха" (золотой угол 137,5 градуса)."""
    c = rho * 1.12 / math.sqrt(count)
    return [(c * math.sqrt(k + 0.5) * math.cos(k * 2.399963), c * math.sqrt(k + 0.5) * math.sin(k * 2.399963))
            for k in range(count)]


@lru_cache(maxsize=64)
def cells_cached(kind, a, b, seed, center, rho):
    """Ячейки Вороного: kind 'V' - симметричные, 'F' - "подсолнух". Результат кэшируется."""
    if kind == "V":
        seeds = symmetric_seeds(a, b, rho, seed, center)
        for _ in range(2):                              # выравнивание ячеек (релаксация Ллойда)
            moved = []
            for s0, c in zip(seeds, voronoi_cells(seeds, rho, 0.0)):
                g = centroid(c) if c else None
                moved.append(g if g and not (center and s0 == (0.0, 0.0)) else s0)
            seeds = moved
    else:
        seeds = fibonacci_seeds(a, rho)
    out = []
    for c in voronoi_cells(seeds, rho, BRIDGE / 2):
        if len(c) < 3:
            continue
        area = abs(poly_area(c))
        per = sum(math.hypot(c[i][0] - c[i - 1][0], c[i][1] - c[i - 1][1]) for i in range(len(c)))
        if area > 14 and 2 * area / per >= 1.6:
            out.append(tuple(chaikin(c, 2)))
    return tuple(out)


def voronoi_holes(core, rho, scale):
    if core[0] == "V":
        _, n_fold, cell_frac, seed, center = core
        return [list(c) for c in cells_cached("V", n_fold, round(cell_frac * rho * scale, 2), seed, center, round(rho, 2))]
    count = min(max(12, int(core[1] / scale ** 2)), int(math.pi * rho * rho / 55))
    return [list(c) for c in cells_cached("F", max(count, 8), 0, 0, False, round(rho, 2))]


def truchet_holes(T, variant, wf, rho):
    """Дуги-"четвертинки" на квадратной сетке (как плитки Труше), разделённые перемычками."""
    T = max(T, (RING_GAP + 3.0) / 0.414)                 # иначе соседние круги из дуг сольются
    r = T / 2
    w = min(max(3.0, wf * T), 0.414 * T - RING_GAP, T * 0.3)
    span = math.pi / 2 - (BRIDGE + w + 0.3) / r
    if w < 2.5 or span * r < 0.8 * w:
        return []
    holes, half = [], int(rho / T) + 2
    for i in range(-half, half):
        for j in range(-half, half):
            cx, cy = (i + 0.5) * T, (j + 0.5) * T
            o = (i + j) % 2 if variant == 0 else int((i >= 0) == (j >= 0))
            corners = (((cx - r, cy - r), 0.0), ((cx + r, cy + r), math.pi)) if o == 0 else \
                      (((cx + r, cy - r), math.pi / 2), ((cx - r, cy + r), 1.5 * math.pi))
            for (kx, ky), a0 in corners:
                a_start = a0 + (math.pi / 2 - span) / 2
                steps = max(8, int(span * r))
                pts = [(kx + r * math.cos(a_start + span * k / steps), ky + r * math.sin(a_start + span * k / steps))
                       for k in range(steps + 1)]
                poly = capsule(pts, w)
                if max(math.hypot(x, y) for x, y in poly) <= rho:
                    holes.append(poly)
    return holes


def hex_holes(pitch, variant, rho):
    """Гексагональная сетка: шестиугольники, скруглённые шестиугольники или круги."""
    apothem = pitch / 2 - BRIDGE / 2
    if apothem < 2.0:
        return []
    if variant == 2:
        base = circle_poly(pitch - BRIDGE)
    else:
        base = [(apothem / math.cos(math.pi / 6) * math.cos(math.radians(30 + 60 * k)),
                 apothem / math.cos(math.pi / 6) * math.sin(math.radians(30 + 60 * k))) for k in range(6)]
        if variant == 1:
            base = chaikin(base, 2)
    holes, half = [], int(rho / pitch) + 2
    for i in range(-half, half + 1):
        for j in range(-half, half + 1):
            cx, cy = pitch * (i + 0.5 * j), pitch * math.sqrt(3) / 2 * j
            pts = shift(base, cx, cy)
            if max(math.hypot(x, y) for x, y in pts) <= rho:
                holes.append(pts)
    return holes


def spiral_holes(arms, w, rho):
    """Спиральные рукава из дуг-капсул (архимедова спираль), как вихрь."""
    gap = BRIDGE + 0.3
    while True:
        delta = w + gap + 0.6                            # шаг между рукавами по радиусу
        k = arms * delta / TAU
        r0 = max(w / 2 + 3.0, 3.2 * k)
        r_end = rho - w / 2
        if r_end - r0 >= 2 * w:
            break
        if arms > 2:
            arms -= 1
        elif w > 3.0:
            w = max(3.0, w - 0.5)
        else:
            return []
    holes = []
    th_max = (r_end - r0) / k
    for a in range(arms):
        base, th = TAU * a / arms, 0.0
        while th < th_max:
            r = r0 + k * th
            dth = max(0.12, min(1.4, 15.0 / r))
            t1 = min(th + dth, th_max)
            if (t1 - th) * (r0 + k * (th + t1) / 2) >= 0.8 * w:
                pts = [(((r0 + k * t) * math.cos(base + t)), ((r0 + k * t) * math.sin(base + t)))
                       for t in (th + (t1 - th) * i / 10 for i in range(11))]
                holes.append(capsule(pts, w))
            th = t1 + (gap + w) / (r0 + k * t1) * 1.0
    c = r0 - w / 2 - gap - 1.0                           # небольшое отверстие в центре
    if c >= 2.5:
        holes.append(circle_poly(c * 1.6))
    return holes


# ---------- Ещё семейства: жадная упаковка, спирограф, папоротник, треугольники, полутон ----------

class Packer:
    """Жадная упаковка: вырез принимается, только если он целиком внутри круга rho
    и не ближе gap к уже принятым вырезам (и к своим симметричным копиям)."""

    def __init__(self, rho, gap, inside=None):
        self.rho, self.gap, self.inside, self.items = rho, gap, inside, []

    @staticmethod
    def circ(poly):
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        return [cx, cy, max(math.hypot(p[0] - cx, p[1] - cy) for p in poly), poly, None]

    def close(self, a, b):
        if math.hypot(a[0] - b[0], a[1] - b[1]) - a[2] - b[2] >= self.gap:
            return False
        for it in (a, b):
            if it[4] is None:
                it[4] = densify(it[3], 1.2)
        # сравниваем только точки, которые вообще могут быть близко
        pa = [p for p in a[4] if math.hypot(p[0] - b[0], p[1] - b[1]) <= b[2] + self.gap]
        pb = [p for p in b[4] if math.hypot(p[0] - a[0], p[1] - a[1]) <= a[2] + self.gap]
        g2 = self.gap * self.gap
        return any((x1 - x2) ** 2 + (y1 - y2) ** 2 < g2 for x1, y1 in pa for x2, y2 in pb)

    def can_add(self, polys):
        """Проверяет, можно ли добавить вырезы. Возвращает список новых элементов или None."""
        new = []
        for poly in polys:
            if self.inside is not None:
                if not self.inside(poly):
                    return None
            elif max(math.hypot(x, y) for x, y in poly) > self.rho:
                return None
            c = self.circ(poly)
            if any(math.hypot(c[0] - d[0], c[1] - d[1]) < 0.4 and abs(c[2] - d[2]) < 0.4 for d in new):
                continue                                  # копия на оси симметрии совпала с оригиналом
            new.append(c)
        for i in range(len(new)):
            for j in range(i + 1, len(new)):
                if self.close(new[i], new[j]):
                    return None
        for c in new:
            for it in self.items:
                if self.close(c, it):
                    return None
        return new

    def try_add(self, polys):
        new = self.can_add(polys)
        if new is None:
            return False
        self.items += new
        return True

    def polys(self):
        return tuple(tuple(it[3]) for it in self.items)


def sym_copies(poly, fold, mirror=True):
    """Копии вреза с симметрией n-го порядка (и зеркалом - как у снежинки)."""
    out = []
    for k in range(fold):
        a = k * TAU / fold
        out.append(rotate(poly, a))
        if mirror and fold > 1:
            out.append(rotate([(x, -y) for x, y in poly], a))
    return out


def star_poly(n, r0, ratio=0.45):
    pts = []
    for k in range(2 * n):
        r = r0 if k % 2 == 0 else r0 * ratio
        a = math.pi * k / n - math.pi / 2
        pts.append((r * math.cos(a), r * math.sin(a)))
    return chaikin(pts, 1)


def element_poly(kind, size):
    """Элемент для россыпи: 0 круг, 1-3 звёзды (4/5/6 лучей), 4 листик, 5 ромб, 6 скруглённый квадрат."""
    if kind == 0:
        return circle_poly(2 * size, 20)
    if kind in (1, 2, 3):
        return star_poly((4, 5, 6)[kind - 1], size * 1.25)
    if kind == 4:
        return hole_shape(0, size * 1.7, size * 0.7, 20)
    if kind == 5:
        a = size * 1.8
        return rotate(rounded_rect(a / math.sqrt(2), a * 0.12), math.pi / 4)
    return rounded_rect(size * 1.6, size * 0.4)


@lru_cache(maxsize=48)
def scatter_cached(fold, kind, orient, seed, rmax, rmin, rho):
    """Россыпь элементов разного размера (от крупных к мелким), плотно упакованная, с симметрией."""
    rnd, pk = random.Random(seed), Packer(rho, BRIDGE + 0.4)
    levels = 16
    for i in range(levels):
        size = rmax * (rmin / rmax) ** (i / (levels - 1))
        for _ in range(110 if fold <= 2 else 70 if fold <= 4 else 45):
            r = max(0.0, rho - size * 1.9) * math.sqrt(rnd.uniform(0, 1))
            th = rnd.uniform(0, TAU) if fold == 1 else rnd.uniform(0, math.pi / fold)
            phi = rnd.uniform(0, TAU) if orient == 0 else th + (0 if orient == 1 else math.pi / 2)
            poly = shift(rotate(element_poly(kind, size), phi), r * math.cos(th), r * math.sin(th))
            pk.try_add(sym_copies(poly, fold, mirror=fold > 1))
    return pk.polys()


def scatter_holes(core, rho, scale):
    _, fold, kind, orient, seed, rf, rmin = core
    rmax = max(rf * rho * scale, rmin * scale + 0.5)
    return [list(p) for p in scatter_cached(fold, kind, orient, seed, round(rmax, 2),
                                            round(max(1.6, rmin * scale), 2), round(rho, 2))]


@lru_cache(maxsize=48)
def fern_cached(fold, ang, leaves, rho, scale):
    """Венок из "папоротников": стебель с парами листьев, повторённый fold раз по кругу."""
    pk = Packer(rho, BRIDGE + 0.4)
    w, phi = 3.2, math.radians(ang)
    r0, r1 = max(5.0, (w + BRIDGE + 0.8) / (2 * math.sin(math.pi / fold))), rho - w / 2 - 0.4
    s_start = max(r0 + 3, 0.26 * rho)                    # листья начинаются не у самого центра
    step = (r1 - s_start - 4) / leaves
    frond = [capsule([(r0 + i * (r1 - r0) / 12, 0.0) for i in range(13)], w)]
    for k in range(leaves):
        s = s_start + (k + 0.5) * step
        avail = s * math.sin(math.pi / fold) - w / 2 - BRIDGE
        L = min(scale * 24 * (1 - 0.35 * k / leaves), (step * math.sin(phi) - BRIDGE - 0.4) / 0.30,
                0.9 * avail / math.sin(phi))
        if L < 5:
            continue
        a = L / 2
        for sg in (1, -1):
            leaf = rotate(hole_shape(0, a, a * 0.27, 24), sg * phi)
            bx, by = s, sg * (w / 2 + BRIDGE + 0.5)
            frond.append(shift(leaf, bx + a * math.cos(sg * phi), by + a * math.sin(sg * phi)))
    for poly in frond:
        pk.try_add([rotate(poly, TAU * k / fold) for k in range(fold)])
    return pk.polys()


def slice_polyline(pts, cum, a, b, step=1.0):
    """Кусок ломаной между расстояниями a и b вдоль неё."""
    out, n = [], max(3, int((b - a) / step))
    j = 0
    for i in range(n + 1):
        d = a + (b - a) * i / n
        while j < len(cum) - 2 and cum[j + 1] < d:
            j += 1
        seg = (cum[j + 1] - cum[j]) or 1.0
        t = (d - cum[j]) / seg
        out.append((pts[j][0] + (pts[j + 1][0] - pts[j][0]) * t, pts[j][1] + (pts[j + 1][1] - pts[j][1]) * t))
    return out


@lru_cache(maxsize=32)
def spiro_cached(kind, a, b, c, w, rho):
    """Кривые-узоры, нарезанные на дуги-"капсулы" (на пересечениях линия "прерывается"):
    kind 0 - спирограф (гипотрохоида R=a, r=b, смещение c*b), 1 - роза (лепестки a/b), 2 - фигура Лиссажу."""
    n, pts = 2400, []
    for i in range(n + 1):
        if kind == 0:
            t = TAU * b * i / n
            R, r = float(a), float(b)
            pts.append(((R - r) * math.cos(t) + c * r * math.cos((R - r) / r * t),
                        (R - r) * math.sin(t) - c * r * math.sin((R - r) / r * t)))
        elif kind == 1:
            t = TAU * b * i / n
            rr = math.cos(a / b * t)
            pts.append((rr * math.cos(t), rr * math.sin(t)))
        else:
            t = TAU * i / n
            pts.append((math.cos(a * t), math.sin(b * t + c)))
    k = (rho - w / 2 - 0.8) / max(math.hypot(x, y) for x, y in pts)
    pts = [(x * k, y * k) for x, y in pts]
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    fold = a if kind in (0, 1) else 1                   # у кривой столько же осей симметрии
    sector = cum[-1] / fold
    gl = BRIDGE + w + 0.6                               # зазор между концами соседних дуг
    nd = max(2, round(sector / (8.0 + gl)))
    while nd > 1 and sector / nd - gl < 0.8 * w:
        nd -= 1
    cycle, pk = sector / nd, Packer(rho, BRIDGE + 0.4)
    for s0 in range(fold):
        for j in range(nd):
            start = s0 * sector + j * cycle + gl / 2
            piece = slice_polyline(pts, cum, start, start + cycle - gl)
            poly = capsule(piece, w)
            length = sum(math.hypot(piece[i][0] - piece[i - 1][0], piece[i][1] - piece[i - 1][1])
                         for i in range(1, len(piece)))
            if abs(abs(poly_area(poly)) / (length * w + math.pi * w * w / 4) - 1) < 0.12:   # без самопересечений
                pk.try_add([poly])
    return pk.polys()


def triangle_holes(L, variant, rho):
    """Треугольная мозаика со скруглёнными углами (вариант 1 - только "вершиной вверх")."""
    inr = L * math.sqrt(3) / 6
    f = 1 - (BRIDGE / 2) / inr
    if f < 0.35:
        return []
    h, holes, half = L * math.sqrt(3) / 2, [], int(rho / L) + 3
    for j in range(-half, half + 1):
        for i in range(-half, half + 1):
            px, py = i * L + j * L / 2, j * h
            up = [(px, py), (px + L, py), (px + L / 2, py + h)]
            down = [(px + L, py), (px + L / 2, py + h), (px + 3 * L / 2, py + h)]
            for tri in (up, down) if variant == 0 else (up,):
                cx, cy = sum(v[0] for v in tri) / 3, sum(v[1] for v in tri) / 3
                poly = chaikin([(cx + (x - cx) * f, cy + (y - cy) * f) for x, y in tri], 2)
                if max(math.hypot(x, y) for x, y in poly) <= rho:
                    holes.append(poly)
    return holes


def gradient_holes(pitch, mode, variant, rho):
    """Полутон: сетка точек, размер которых плавно меняется (центр-край, волны, вихрь)."""
    dmax, dmin = pitch - BRIDGE, 2.6
    if dmax < 3.6:
        return []
    holes, half = [], int(rho / pitch) + 2
    for j in range(-half, half + 1):
        for i in range(-half, half + 1):
            cx, cy = pitch * (i + 0.5 * j), pitch * math.sqrt(3) / 2 * j
            r = math.hypot(cx, cy)
            if r + dmax / 2 > rho:
                continue
            t = r / rho
            f = (1 - 0.8 * t, 0.2 + 0.8 * t, 0.5 + 0.5 * math.cos(TAU * t * 2.5),
                 0.5 + 0.5 * math.cos(3 * math.atan2(cy, cx) - 7 * t))[mode]
            if f < 0.1:
                continue
            d = dmin + (dmax - dmin) * min(f, 1.0)
            base = circle_poly(d, 20) if variant == 0 else \
                rotate(rounded_rect(d / math.sqrt(2), 0.25 * d / math.sqrt(2)), math.pi / 4)
            holes.append(shift(base, cx, cy))
    return holes


def make_piece(spec, kerf=0.0):
    """Строит деталь: внешний контур + список вырезов."""
    size, shape = spec["size"], spec["shape"]
    R = size / 2
    usable = R * PERIM_MIN[shape] - EDGE
    holes, rho, arcs = [], usable, spec["arcs"]
    if arcs:                                             # кольца дуг от края внутрь
        amp = (arcs[0][2] if len(arcs[0]) > 2 else 0.0) * R
        m, rc, w_prev = arcs[0][0], None, 0.0
        for idx, a in enumerate(arcs):
            n, w = a[0], max(3.0, a[1] * R)
            if rc is None:
                rc = usable - w / 2 - amp
            else:
                slope = amp * m / max(rc - w, 5.0)
                rc -= (w_prev + w) / 2 + RING_GAP * math.sqrt(1 + slope * slope)
            if rc - w / 2 - amp < 8:
                break
            ring, _ = ring_dashes(rc, w, n, amp, m, 0.5 * TAU / n * (idx % 2))
            if not ring:
                break
            holes += ring
            w_prev, rho = w, rc - w / 2 - amp - RING_GAP
    core, scale = spec["core"], spec["scale"]
    if rho > 8:
        kind = core[0]
        if kind == "L":
            _, variant, pf, rnd, off = core
            holes += lattice_holes(variant, max(pf * R * scale, BRIDGE + 2.5), rnd, off, rho)
        elif kind == "R":
            holes += rosette_holes(core[1], core[2], rho, scale)
        elif kind in ("V", "F"):
            holes += voronoi_holes(core, rho, scale)
        elif kind == "T":
            holes += truchet_holes(core[1] * R * scale, core[2], core[3], rho)
        elif kind == "H":
            holes += hex_holes(max(core[1] * R * scale, BRIDGE + 4.5), core[2], rho)
        elif kind == "S":
            holes += spiral_holes(core[1], max(3.0, core[2] * R * scale), rho)
        elif kind == "B":
            holes += scatter_holes(core, rho, scale)
        elif kind == "N":
            holes += [list(h) for h in fern_cached(core[1], core[2], core[3], round(rho, 2), round(scale, 2))]
        elif kind == "K":
            holes += [list(h) for h in spiro_cached(core[1], core[2], core[3], core[4],
                                                    round(max(2.6, core[5] * R * scale), 2), round(rho, 2))]
        elif kind == "A":
            holes += triangle_holes(max(core[1] * R * scale, 10.0), core[2], rho)
        elif kind == "G":
            holes += gradient_holes(max(core[1] * R * scale, BRIDGE + 3.6), core[2], core[3], rho)
    if kerf:
        holes = [offset_poly(h, -kerf / 2) for h in holes]
    return {"outer": outline(shape, size, kerf / 2), "holes": holes}


def densify(poly, step=1.0):
    out, n = [], len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        k = max(1, int(math.hypot(bx - ax, by - ay) / step))
        out += [(ax + (bx - ax) * t / k, ay + (by - ay) * t / k) for t in range(k)]
    return out


def min_gap(piece, shape, size):
    """Минимальная перемычка (мм): между вырезами и от выреза до края."""
    R = size / 2
    pts = [(hid, x, y) for hid, h in enumerate(piece["holes"]) for x, y in densify(h)]
    if not pts:
        return None
    best = min(R * perimeter_radius(shape, math.atan2(y, x)) - math.hypot(x, y) for _, x, y in pts)
    cell, grid = 3.0, {}
    for item in pts:
        grid.setdefault((int(item[1] // cell), int(item[2] // cell)), []).append(item)
    for (gx, gy), lst in grid.items():
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for h1, x1, y1 in lst:
                    for h2, x2, y2 in grid.get((gx + dx, gy + dy), ()):
                        if h1 < h2:
                            best = min(best, math.hypot(x1 - x2, y1 - y2))
    return best


def bbox(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def pack(pieces, sheet):
    """Раскладка деталей по листам "полками". Возвращает список листов или None."""
    W, H = sheet
    sheets, current = [], []
    x = y = MARGIN
    row_h = 0
    for idx, piece in enumerate(pieces):
        x0, y0, x1, y1 = bbox(piece["outer"])
        w, h = x1 - x0, y1 - y0
        if w > W - 2 * MARGIN or h > H - 2 * MARGIN:
            return None
        if x + w > W - MARGIN:
            x, y, row_h = MARGIN, y + row_h + GAP, 0
        if y + h > H - MARGIN:
            sheets.append(current)
            current, x, y, row_h = [], MARGIN, MARGIN, 0
        current.append((idx, x - x0, y - y0))
        x += w + GAP
        row_h = max(row_h, h)
    sheets.append(current)
    return sheets



# ====================== Файлы для станка ======================

def path_d(pts, dx, dy):
    return "M" + "L".join(f"{x + dx:.3f} {y + dy:.3f}" for x, y in pts) + "Z"


def build_svg(items, pieces, sheet):
    """SVG одного листа. Красный - рез: сначала вырезы, потом внешний контур."""
    W, H = sheet
    cut = [f'<path d="{path_d(h, dx, dy)}"/>' for idx, dx, dy in items for h in pieces[idx]["holes"]]
    cut += [f'<path d="{path_d(pieces[idx]["outer"], dx, dy)}"/>' for idx, dx, dy in items]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}">\n'
            f'<g id="CUT" fill="none" stroke="#ff0000" stroke-width="0.1">\n' + "\n".join(cut) + '\n</g>\n</svg>')


def build_dxf(items, pieces, sheet):
    """DXF (R12) одного листа, слой CUT."""
    H = sheet[1]
    out = ["0", "SECTION", "2", "ENTITIES"]

    def polyline(pts, dx, dy):
        out.extend(["0", "POLYLINE", "8", "CUT", "66", "1", "70", "1"])
        for x, y in pts:
            out.extend(["0", "VERTEX", "8", "CUT", "10", f"{x + dx:.3f}", "20", f"{H - (y + dy):.3f}"])
        out.extend(["0", "SEQEND", "8", "CUT"])

    for idx, dx, dy in items:
        for h in pieces[idx]["holes"]:
            polyline(h, dx, dy)
    for idx, dx, dy in items:
        polyline(pieces[idx]["outer"], dx, dy)
    out.extend(["0", "ENDSEC", "0", "EOF"])
    return "\n".join(out)


# ====================== Случайный орнамент ======================

def random_spec():
    for _ in range(14):
        fam = random.choice("LRVVFTHSBBKNAGG")
        if fam == "L":
            core = ("L", random.randint(0, 3), random.choice([0.14, 0.17, 0.20, 0.24]),
                    random.choice([0.15, 0.3, 0.5]), random.randint(0, 1))
        elif fam == "R":
            counts = sorted(random.sample([6, 8, 10, 12, 16, 20, 24], random.randint(2, 3)))
            rings, used = [], 4.0
            for i, n in enumerate(counts):
                a = random.uniform(4.5, 8.5)
                if used + 2 * a + BRIDGE > USABLE_REF:
                    break
                used += 2 * a + BRIDGE
                rings.append((random.randint(0, 5), n, round(a, 1), i % 2))
            core = ("R", random.choice([0, 0, 4.0, 5.0, 6.0]), rings)
        elif fam == "V":
            core = ("V", random.choice([4, 5, 6, 8]), random.choice([0.22, 0.26, 0.30, 0.34]),
                    random.randint(1, 999), random.choice([True, False]))
        elif fam == "F":
            core = ("F", random.choice([45, 60, 75, 90]))
        elif fam == "T":
            core = ("T", random.choice([0.24, 0.28, 0.32]), random.randint(0, 1), random.choice([0.18, 0.22]))
        elif fam == "H":
            core = ("H", random.choice([0.16, 0.18, 0.20]), random.randint(0, 2))
        elif fam == "S":
            core = ("S", random.randint(3, 6), random.choice([0.06, 0.07, 0.08]))
        elif fam == "B":
            core = ("B", random.choice([1, 4, 5, 6, 8]), random.randint(0, 6), random.randint(0, 2),
                    random.randint(1, 999), random.choice([0.15, 0.18]), random.choice([1.8, 2.2]))
        elif fam == "K":
            core = ("K",) + random.choice([(0, 7, 3, 1.6), (0, 9, 4, 1.3), (1, 7, 3, 0), (1, 5, 2, 0),
                                         (1, 5, 1, 0), (2, 3, 2, 0.5), (2, 5, 4, 0.4), (2, 3, 4, 0.8)]) + (0.04,)
        elif fam == "N":
            core = ("N", random.choice([3, 3, 4]), random.choice([50, 55, 60]), random.choice([3, 4]))
        elif fam == "A":
            core = ("A", random.choice([0.22, 0.26, 0.30]), random.randint(0, 1))
        else:
            core = ("G", random.choice([0.14, 0.16, 0.18]), random.randint(0, 3), random.randint(0, 1))
        wavy = random.random() < 0.3
        n_first = random.choice([12, 16, 18])
        arcs = [(n_first, 0.07, 0.03 if wavy else 0.0)] * random.choice([0, 1, 1, 2, 3])
        spec = {"core": core, "arcs": arcs, "shape": random.randint(0, 4), "scale": 1.0, "size": 100}
        if len(make_piece(spec)["holes"]) >= 8:
            return spec
    return template_spec(random.choice(TEMPLATES))


def template_spec(t, size=100):
    name, core, arcs, shape = t
    return {"core": core, "arcs": list(arcs), "shape": shape, "scale": 1.0, "size": size}


# ====================== Конструктор: модель узора ======================

TOOLS = ["Круг", "Лепесток", "Капля", "Ромб", "Прорезь", "Звезда", "Квадрат", "Дуга"]
FOLDS = [1, 2, 3, 4, 5, 6, 8, 12]
MSG_OK = "Клик - поставить элемент  |  правая кнопка - удалить  |  колесо - размер"


def rrect(w, h, rc, n=6):
    """Скруглённый прямоугольник w x h."""
    hw, hh = w / 2, h / 2
    rc = max(0.01, min(rc, hw - 0.01, hh - 0.01))
    pts = []
    for cx, cy, a0 in ((hw - rc, hh - rc, 0), (rc - hw, hh - rc, 90), (rc - hw, rc - hh, 180), (hw - rc, rc - hh, 270)):
        for k in range(n + 1):
            t = math.radians(a0 + 90 * k / n)
            pts.append((cx + rc * math.cos(t), cy + rc * math.sin(t)))
    return pts


def tool_poly(tool, length, thick):
    """Контур элемента: x - вдоль длины, центр в (0, 0). length - полная длина, thick - ширина/длина."""
    a = length / 2
    b = max(0.5, min(a, a * thick))
    if tool == 0:
        return circle_poly(length, 28)
    if tool == 1:
        return hole_shape(0, a, b, 28)
    if tool == 2:
        return hole_shape(3, a, b, 28)
    if tool == 3:
        return hole_shape(2, a, b, 28)
    if tool == 4:
        return hole_shape(5, a, b, 28)
    if tool == 5:
        return star_poly(5, a)
    return rrect(length, max(1.0, length * thick), min(length, length * thick) * 0.25)


def arc_poly(rc, theta, a, w):
    """Дуга длиной 2a и шириной w вдоль окружности радиуса rc с центром в направлении theta."""
    alpha = a / rc
    steps = max(8, int(2 * a))
    pts = [(rc * math.cos(theta - alpha + 2 * alpha * i / steps), rc * math.sin(theta - alpha + 2 * alpha * i / steps))
           for i in range(steps + 1)]
    return capsule(pts, w)


def dedupe(polys):
    out, circs = [], []
    for p in polys:
        c = Packer.circ(p)
        if any(math.hypot(c[0] - d[0], c[1] - d[1]) < 0.4 and abs(c[2] - d[2]) < 0.4 for d in circs):
            continue
        out.append(p)
        circs.append(c)
    return out


def point_in_poly(x, y, poly):
    inside, n = False, len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def element_copies(p, x, y, length=None):
    """Элемент в точке (x, y) со всеми симметричными копиями. p - словарь настроек инструмента.
    Возвращает (копии, причина_отказа)."""
    tool, thick = p["tool"], p["thick"]
    length = length or p["length"]
    r, th = math.hypot(x, y), math.atan2(y, x)
    b = max(0.5, min(length / 2, length / 2 * thick))
    if tool == 7:
        if r < length * 0.65 + 4:
            return None, "Дуге нужно место - отодвиньте от центра"
        poly = arc_poly(r, th, length / 2, 2 * b)
    else:
        phi = th if p["orient"] == "radial" else th + math.pi / 2 if p["orient"] == "circle" else math.radians(p["angle"])
        poly = shift(rotate(tool_poly(tool, length, thick), phi), x, y)
    min_w = {0: length / 2, 5: length / 2 * 0.45}.get(tool, b)
    if min_w < 1.2:
        return None, "Слишком тонкий элемент - увеличьте размер или толщину"
    return dedupe(sym_copies(poly, p["fold"], p["mirror"])), None


class Pattern:
    """Узор: список групп вырезов (группа = элемент со всеми симметричными копиями)."""

    def __init__(self):
        self.groups, self.shape, self.size = [], 0, 100.0
        self.flat, self.owner = [], []
        self.checker = Packer(0, BRIDGE + 0.3)

    def rebuild(self):
        self.flat = [Packer.circ(p) for g in self.groups for p in g]
        self.owner = [gi for gi, g in enumerate(self.groups) for _ in g]

    def holes(self):
        return [p for g in self.groups for p in g]

    def snapshot(self):
        return ([list(g) for g in self.groups], self.shape, self.size)

    def restore(self, snap):
        self.groups, self.shape, self.size = [list(g) for g in snap[0]], snap[1], snap[2]
        self.rebuild()

    def load_holes(self, holes, shape, size):
        self.groups, self.shape, self.size = [[h] for h in holes], shape, float(size)
        self.rebuild()

    def inside(self, poly):
        R = self.size / 2
        return all(math.hypot(x, y) <= R * perimeter_radius(self.shape, math.atan2(y, x)) - EDGE * 1.15
                   for x, y in poly)

    def check(self, copies):
        """None - можно ставить, иначе текст причины."""
        if not all(self.inside(p) for p in copies):
            return "Слишком близко к краю"
        cs = [Packer.circ(p) for p in copies]
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                if self.checker.close(cs[i], cs[j]):
                    return "Копии мешают друг другу - уменьшите размер или симметрию"
        for c in cs:
            for it in self.flat:
                if self.checker.close(c, it):
                    return "Нужна перемычка не меньше %.1f мм до соседнего выреза" % BRIDGE
        return None

    def add(self, copies):
        self.groups.append(list(copies))
        self.rebuild()

    def delete_at(self, x, y, fold, mirror):
        """Удаляет вырез под точкой и все его симметричные копии. Возвращает True, если что-то удалено."""
        hit = next((k for k, c in enumerate(self.flat) if point_in_poly(x, y, c[3])), None)
        if hit is None:
            return False
        images = [Packer.circ(p) for p in sym_copies(self.flat[hit][3], fold, mirror)]
        kill = {self.owner[hit]}
        for gi, g in enumerate(self.groups):
            for p in g:
                c = Packer.circ(p)
                if any(math.hypot(c[0] - m[0], c[1] - m[1]) < 1.2 and abs(c[2] - m[2]) < 0.8 for m in images):
                    kill.add(gi)
        self.groups = [g for i, g in enumerate(self.groups) if i not in kill]
        self.rebuild()
        return True

    def prune_outside(self):
        before = len(self.groups)
        self.groups = [g for g in self.groups if all(self.inside(p) for p in g)]
        self.rebuild()
        return before - len(self.groups)

    def scale_to(self, new_size):
        f = new_size / self.size
        self.groups = [[[(x * f, y * f) for x, y in p] for p in g] for g in self.groups]
        self.size = float(new_size)
        self.rebuild()

    def fill(self, params, fold, seconds=1.5):
        """Добавляет элементы в свободные места (от крупных к мелким). Возвращает число добавленных."""
        t0, added = time.time(), 0
        R = self.size / 2
        for factor in (1.0, 0.8, 0.65, 0.5):
            for _ in range(120):
                if time.time() - t0 > seconds:
                    return added
                r, th = R * math.sqrt(random.random()), random.uniform(0, TAU)
                copies, why = element_copies(params, r * math.cos(th), r * math.sin(th), params["length"] * factor)
                if copies and self.check(copies) is None:
                    self.add(copies)
                    added += 1
        return added

    def piece(self, kerf=0.0):
        """Деталь для станка: внешний контур + вырезы (с компенсацией ширины реза)."""
        holes = [offset_poly(h, -kerf / 2) if kerf else h for h in self.holes()]
        return {"outer": outline(self.shape, self.size, kerf / 2), "holes": holes}


# ====================== Оформление ======================

BG, CARD, INK, MUTED, LINE = "#f4f1ec", "#ffffff", "#2b2622", "#7a716a", "#ddd5cb"
ACCENT, ACCENT_D, OK, WARN, BAD = "#b5532f", "#97431f", "#2e7d4f", "#b86e00", "#c0392b"
CHIP, CHIP_H = "#ebe5dd", "#e0d8ce"
CUTRED = "#e0241b"


def draw_piece(cv, piece, cx, cy, scale, width=2, tags=()):
    """Белая заготовка, красный контур, чёрные вырезы."""
    def conv(pts):
        return [v for x, y in pts for v in (cx + x * scale, cy + y * scale)]
    cv.create_polygon(conv(piece["outer"]), fill="white", outline=CUTRED, width=width, tags=tags)
    for h in piece["holes"]:
        cv.create_polygon(conv(h), fill="#111111", outline="", tags=tags)


class Tooltip:
    """Всплывающая подсказка."""
    def __init__(self, widget, text):
        self.widget, self.text, self.tip = widget, text, None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, _e=None):
        if self.tip:
            return
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{self.widget.winfo_rootx() + 10}+{self.widget.winfo_rooty() + self.widget.winfo_height() + 4}")
        tk.Label(self.tip, text=self.text, bg=INK, fg="white", padx=8, pady=4).pack()

    def hide(self, _e=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


# ====================== Окно программы ======================

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Конструктор подстаканника для лазерной резки")
        self.geometry("1180x780")
        self.minsize(1000, 700)
        self.configure(bg=BG)
        self.pat = Pattern()
        self.undo, self.redo = [], []
        self.loading = False
        self.mouse = None
        self.scene_job = None
        self.flash_job = None
        self.tool = tk.IntVar(value=1)
        self.length = tk.DoubleVar(value=14.0)
        self.thick = tk.DoubleVar(value=0.40)
        self.orient = tk.StringVar(value="radial")
        self.angle = tk.DoubleVar(value=0.0)
        self.fold = tk.IntVar(value=6)
        self.mirror = tk.BooleanVar(value=True)
        self.shape_var = tk.StringVar(value=PERIMETERS[0])
        self.size_var = tk.IntVar(value=100)
        self.setup_style()
        self.build_ui()
        self.bind("<Control-z>", lambda e: self.do_undo())
        self.bind("<Control-y>", lambda e: self.do_redo())
        self.bind("<Control-Z>", lambda e: self.do_redo())
        self.bind("<Control-s>", lambda e: self.open_export())
        self.after(100, self.load_random)

    # ---------- стили ----------
    def setup_style(self):
        base = tkfont.nametofont("TkDefaultFont")
        base.configure(size=10)
        fam = base.actual("family")
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=INK, font=(fam, 10))
        st.configure("TFrame", background=BG)
        st.configure("TLabel", background=BG, foreground=INK)
        st.configure("H2.TLabel", font=(fam, 8, "bold"), foreground=MUTED)
        st.configure("Muted.TLabel", foreground=MUTED)
        for name, bg, fg, hover in (("Dark", INK, "white", "#000000"), ("Sec", CHIP, INK, CHIP_H)):
            st.configure(f"{name}.TButton", background=bg, foreground=fg, padding=(10, 8), borderwidth=0, focuscolor=bg,
                         font=(fam, 10, "bold" if name == "Dark" else "normal"))
            st.map(f"{name}.TButton", background=[("disabled", CHIP), ("active", hover), ("pressed", hover)],
                   foreground=[("disabled", "#b5ada5")])
        for name, pad in (("Seg", (10, 7)), ("Mini", (7, 5))):
            st.configure(f"{name}.Toolbutton", padding=pad, background=CHIP, foreground=INK, borderwidth=0,
                         focuscolor=CHIP, relief="flat", anchor="center")
            st.map(f"{name}.Toolbutton", background=[("selected", ACCENT), ("active", CHIP_H)],
                   foreground=[("selected", "white")])
        st.configure("TCombobox", fieldbackground="white", background=CHIP, arrowsize=14, padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", "white")], foreground=[("readonly", INK)])
        st.configure("TSpinbox", fieldbackground="white", arrowsize=12, padding=3)
        st.configure("Horizontal.TScale", background=BG)

    # ---------- интерфейс ----------
    def build_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        main = ttk.Frame(self)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=1)

        left = ttk.Frame(main, padding=(16, 16, 8, 8))
        left.grid(row=0, column=0, sticky="nsew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(left, bg="#faf8f5", highlightthickness=1, highlightbackground=LINE, cursor="crosshair")
        self.canvas.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Frame(left)
        bar.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.info = tk.Label(bar, bg=BG, fg=INK, anchor="w")
        self.info.pack(side="left")
        self.hint = tk.Label(bar, text=MSG_OK, bg=BG, fg=MUTED, anchor="e")
        self.hint.pack(side="right")
        for ev, fn in (("<Configure>", lambda e: self.schedule_scene()), ("<Motion>", self.on_motion),
                       ("<Leave>", self.on_leave), ("<Button-1>", self.on_place), ("<Button-2>", self.on_delete),
                       ("<Button-3>", self.on_delete), ("<MouseWheel>", self.on_wheel),
                       ("<Button-4>", self.on_wheel), ("<Button-5>", self.on_wheel)):
            self.canvas.bind(ev, fn)

        side = ttk.Frame(main, padding=(8, 16, 16, 16), width=330)
        side.grid(row=0, column=1, sticky="ns")
        side.pack_propagate(False)

        ttk.Button(side, text="Сохранить для станка", style="Dark.TButton", takefocus=False,
                   command=self.open_export).pack(side="bottom", fill="x")

        row = ttk.Frame(side)
        row.pack(fill="x")
        for text, cmd in (("Случайный", self.load_random), ("Шаблоны", self.open_gallery),
                          ("Заполнить", self.do_fill), ("Очистить", self.do_clear)):
            ttk.Button(row, text=text, style="Sec.TButton", takefocus=False, command=cmd).pack(side="left", padx=(0, 4))
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(6, 0))
        self.undo_btn = ttk.Button(row, text="Отменить", style="Sec.TButton", takefocus=False, command=self.do_undo)
        self.undo_btn.pack(side="left", padx=(0, 4))
        self.redo_btn = ttk.Button(row, text="Вернуть", style="Sec.TButton", takefocus=False, command=self.do_redo)
        self.redo_btn.pack(side="left")

        ttk.Label(side, text="ЭЛЕМЕНТ", style="H2.TLabel").pack(anchor="w", pady=(14, 4))
        self.build_tools(side)
        self.slider(side, "Размер, мм", self.length, 4, 40, "{:.0f}")
        self.thick_scale = None
        self.thick_row = self.slider(side, "Толщина", self.thick, 0.15, 1.0, "{:.2f}", keep="thick")
        self.orient_seg = ttk.Frame(side)
        self.orient_seg.pack(fill="x", pady=(8, 0))
        for text, val in (("К центру", "radial"), ("По кругу", "circle"), ("Свой угол", "angle")):
            ttk.Radiobutton(self.orient_seg, text=text, value=val, variable=self.orient, style="Seg.Toolbutton",
                            takefocus=False, command=self.on_orient).pack(side="left", fill="x", expand=True)
        self.angle_frame = ttk.Frame(side)
        self.slider(self.angle_frame, "Угол, градусов", self.angle, 0, 180, "{:.0f}")

        ttk.Label(side, text="СИММЕТРИЯ", style="H2.TLabel").pack(anchor="w", pady=(14, 4))
        row = ttk.Frame(side)
        row.pack(fill="x")
        for f in FOLDS:
            ttk.Radiobutton(row, text=str(f), value=f, variable=self.fold, style="Mini.Toolbutton", takefocus=False,
                            command=self.refresh_ghost).pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(side, text="Зеркальная", variable=self.mirror, takefocus=False,
                        command=self.refresh_ghost).pack(anchor="w", pady=(6, 0))

        ttk.Label(side, text="ПОДСТАКАННИК", style="H2.TLabel").pack(anchor="w", pady=(14, 4))
        row = ttk.Frame(side)
        row.pack(fill="x")
        ttk.Label(row, text="Край").pack(side="left")
        cb = ttk.Combobox(row, textvariable=self.shape_var, values=PERIMETERS, state="readonly", width=20)
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: self.on_shape())
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Диаметр, мм").pack(side="left")
        ttk.Spinbox(row, textvariable=self.size_var, from_=70, to=120, increment=5, width=6,
                    command=self.on_size).pack(side="right")
        self.size_var.trace_add("write", lambda *a: self.on_size())
        self.on_orient()
        self.on_tool()

    def build_tools(self, parent):
        grid = ttk.Frame(parent)
        grid.pack(fill="x")
        small = tkfont.nametofont("TkDefaultFont").copy()
        small.configure(size=8)
        self.tool_frames = []
        for i, name in enumerate(TOOLS):
            fr = tk.Frame(grid, bg=LINE, cursor="hand2")
            cv = tk.Canvas(fr, width=70, height=56, bg=CARD, highlightthickness=0)
            cv.pack(padx=2, pady=2)
            if i == 7:
                pts = capsule([(14 * math.cos(math.radians(a)), 14 * math.sin(math.radians(a)))
                               for a in range(-55, 56, 11)], 6)
            else:
                pts = tool_poly(i, 30, 0.5)
            x0, y0, x1, y1 = bbox(pts)
            k = min(30 / max(x1 - x0, 1), 24 / max(y1 - y0, 1), 1.2)
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            cv.create_polygon([v for x, y in pts for v in (35 + (x - mx) * k, 22 + (y - my) * k)],
                              fill=INK, outline="")
            cv.create_text(35, 47, text=name, fill=MUTED, font=small)
            fr.grid(row=i // 4, column=i % 4, padx=2, pady=2)
            for w in (fr, cv):
                w.bind("<Button-1>", lambda e, i=i: self.select_tool(i))
            self.tool_frames.append(fr)

    def slider(self, parent, text, var, lo, hi, fmt, keep=None):
        box = ttk.Frame(parent)
        box.pack(fill="x", pady=(8, 0))
        head = ttk.Frame(box)
        head.pack(fill="x")
        ttk.Label(head, text=text).pack(side="left")
        val = ttk.Label(head, text=fmt.format(var.get()), style="Muted.TLabel")
        val.pack(side="right")
        sc = ttk.Scale(box, from_=lo, to=hi, variable=var, command=lambda v: (val.config(text=fmt.format(float(v))),
                                                                              self.refresh_ghost()))
        sc.pack(fill="x")
        var.trace_add("write", lambda *a: val.config(text=fmt.format(var.get())))
        if keep == "thick":
            self.thick_scale = sc
        return box

    # ---------- настройки инструмента ----------
    def params(self):
        return {"tool": int(self.tool.get()), "length": float(self.length.get()), "thick": float(self.thick.get()),
                "orient": self.orient.get(), "angle": float(self.angle.get()),
                "fold": int(self.fold.get()), "mirror": bool(self.mirror.get())}

    def select_tool(self, i):
        self.tool.set(i)
        self.on_tool()

    def on_tool(self):
        for k, fr in enumerate(self.tool_frames):
            fr.configure(bg=ACCENT if k == self.tool.get() else LINE)
        self.thick_scale.state(["disabled"] if self.tool.get() in (0, 5) else ["!disabled"])
        self.refresh_ghost()

    def on_orient(self):
        if self.orient.get() == "angle":
            self.angle_frame.pack(fill="x", after=self.orient_seg)
        else:
            self.angle_frame.pack_forget()
        self.refresh_ghost()

    # ---------- история ----------
    def push_undo(self):
        self.undo = (self.undo + [self.pat.snapshot()])[-60:]
        self.redo = []

    def apply_vars(self):
        self.loading = True
        self.shape_var.set(PERIMETERS[self.pat.shape])
        self.size_var.set(int(round(self.pat.size)))
        self.loading = False

    def do_undo(self):
        if self.undo:
            self.redo.append(self.pat.snapshot())
            self.pat.restore(self.undo.pop())
            self.apply_vars()
            self.after_change()

    def do_redo(self):
        if self.redo:
            self.undo.append(self.pat.snapshot())
            self.pat.restore(self.redo.pop())
            self.apply_vars()
            self.after_change()

    # ---------- действия ----------
    def busy(self, on):
        self.config(cursor="watch" if on else "")
        self.update_idletasks()

    def load_spec(self, spec):
        self.push_undo()
        spec["size"] = int(self.pat.size)
        piece = make_piece(spec)
        self.pat.load_holes(piece["holes"], spec["shape"], spec["size"])
        self.apply_vars()
        self.after_change()

    def load_random(self):
        self.busy(True)
        try:
            self.load_spec(random_spec())
        finally:
            self.busy(False)

    def load_template(self, i):
        self.busy(True)
        try:
            self.load_spec(template_spec(TEMPLATES[i]))
        finally:
            self.busy(False)

    def do_clear(self):
        if self.pat.groups:
            self.push_undo()
            self.pat.groups = []
            self.pat.rebuild()
            self.after_change()

    def do_fill(self):
        self.busy(True)
        try:
            self.push_undo()
            added = self.pat.fill(self.params(), int(self.fold.get()))
            if not added:
                self.undo.pop()
                self.flash("Свободного места для такого элемента нет - уменьшите размер", WARN)
            else:
                self.after_change()
        finally:
            self.busy(False)

    def on_shape(self):
        if self.loading:
            return
        new = PERIMETERS.index(self.shape_var.get())
        if new == self.pat.shape:
            return
        self.push_undo()
        self.pat.shape = new
        removed = self.pat.prune_outside()
        self.after_change()
        if removed:
            self.flash(f"Удалено вырезов, не поместившихся в новый край: {removed}", WARN)

    def on_size(self):
        if self.loading:
            return
        try:
            new = max(70, min(120, int(self.size_var.get())))
        except (ValueError, tk.TclError):
            return
        if new != int(self.pat.size):
            self.push_undo()
            self.pat.scale_to(new)
            self.after_change()

    def after_change(self):
        self.schedule_scene(now=True)
        self.update_info()

    # ---------- холст ----------
    def view(self):
        W, H = max(self.canvas.winfo_width(), 60), max(self.canvas.winfo_height(), 60)
        return W / 2, H / 2, min(W, H) / (self.pat.size * 1.3)

    def to_mm(self, px, py):
        cx, cy, k = self.view()
        return (px - cx) / k, (py - cy) / k

    def schedule_scene(self, now=False):
        if self.scene_job:
            self.after_cancel(self.scene_job)
            self.scene_job = None
        if now:
            self.draw_scene()
        else:
            self.scene_job = self.after(50, self.draw_scene)

    def draw_scene(self):
        self.scene_job = None
        cv = self.canvas
        cv.delete("all")
        cx, cy, k = self.view()
        W, H = cx * 2, cy * 2
        step = 10 * k
        x = cx % step
        while x < W:
            cv.create_line(x, 0, x, H, fill="#eee8df")
            x += step
        y = cy % step
        while y < H:
            cv.create_line(0, y, W, y, fill="#eee8df")
            y += step
        piece = {"outer": outline(self.pat.shape, self.pat.size), "holes": []}
        draw_piece(cv, piece, cx, cy, k)
        fold, R = int(self.fold.get()), self.pat.size / 2 * 1.08 * k
        if fold > 1:                                                    # оси симметрии
            mirror = self.mirror.get()
            for j in range(fold):
                a = j * (math.pi if mirror else TAU) / fold
                cv.create_line(cx - R * math.cos(a) * mirror, cy - R * math.sin(a) * mirror,
                               cx + R * math.cos(a), cy + R * math.sin(a), fill="#d5dbe8", dash=(4, 4))
        for h in self.pat.holes():
            cv.create_polygon([v for px, py in h for v in (cx + px * k, cy + py * k)], fill="#111111", outline="")
        self.refresh_ghost()

    def refresh_ghost(self):
        self.canvas.delete("ghost")
        if not self.mouse or not self.tool_frames:
            return
        x, y = self.to_mm(*self.mouse)
        copies, why = element_copies(self.params(), x, y)
        why = why or (self.pat.check(copies) if copies else "")
        cx, cy, k = self.view()
        good = not why
        for p in copies or []:
            self.canvas.create_polygon([v for px, py in p for v in (cx + px * k, cy + py * k)],
                                       fill="#bfe3cb" if good else "#f4b6b1",
                                       outline=OK if good else BAD, width=2, tags="ghost")
        self.hint.config(text=MSG_OK if good else why, fg=MUTED if good else BAD)

    def on_motion(self, e):
        self.mouse = (e.x, e.y)
        self.refresh_ghost()

    def on_leave(self, _e):
        self.mouse = None
        self.canvas.delete("ghost")
        self.hint.config(text=MSG_OK, fg=MUTED)

    def on_place(self, e):
        x, y = self.to_mm(e.x, e.y)
        copies, why = element_copies(self.params(), x, y)
        if not copies or self.pat.check(copies):
            return
        self.push_undo()
        self.pat.add(copies)
        self.after_change()

    def on_delete(self, e):
        x, y = self.to_mm(e.x, e.y)
        snap = self.pat.snapshot()
        if self.pat.delete_at(x, y, int(self.fold.get()), bool(self.mirror.get())):
            self.undo = (self.undo + [snap])[-60:]
            self.redo = []
            self.after_change()

    def on_wheel(self, e):
        step = 1 if (getattr(e, "delta", 0) > 0 or getattr(e, "num", 0) == 4) else -1
        self.length.set(max(4, min(40, round(float(self.length.get())) + step)))
        self.refresh_ghost()

    # ---------- состояние ----------
    def update_info(self):
        n = len(self.pat.groups)
        holes = self.pat.holes()
        self.undo_btn.state(["!disabled"] if self.undo else ["disabled"])
        self.redo_btn.state(["!disabled"] if self.redo else ["disabled"])
        if not holes:
            self.info.config(text="Узор пуст - ставьте элементы кликом", fg=MUTED)
            return
        gap = min_gap({"holes": holes}, self.pat.shape, self.pat.size)
        if gap is not None and gap < 1.5:
            self.info.config(text=f"Элементов: {n}  |  тонкие перемычки: {gap:.1f} мм - могут порваться", fg=WARN)
        else:
            self.info.config(text=f"Элементов: {n}  |  перемычки в норме (от {gap:.1f} мм)", fg=OK)

    def flash(self, text, color=OK, ms=6000):
        self.hint.config(text=text, fg=color)
        if self.flash_job:
            self.after_cancel(self.flash_job)
        self.flash_job = self.after(ms, lambda: self.hint.config(text=MSG_OK, fg=MUTED))

    # ---------- шаблоны ----------
    def open_gallery(self):
        win = tk.Toplevel(self)
        win.title("Шаблоны")
        win.configure(bg=BG)
        win.geometry("560x560")
        box = ttk.Frame(win)
        box.pack(fill="both", expand=True, padx=10, pady=10)
        cv = tk.Canvas(box, bg=BG, highlightthickness=0)
        bar = ttk.Scrollbar(box, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(cv, bg=BG)
        cv.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))

        def wheel(e):
            cv.yview_scroll(-1 if (e.delta > 0 or e.num == 4) else 1, "units")

        small = tkfont.nametofont("TkDefaultFont").copy()
        small.configure(size=8)
        thumbs = []
        for i, t in enumerate(TEMPLATES):
            fr = tk.Frame(inner, bg=CARD, highlightthickness=1, highlightbackground=LINE, cursor="hand2")
            c = tk.Canvas(fr, width=96, height=96, bg=CARD, highlightthickness=0)
            c.pack()
            lab = tk.Label(fr, text=t[0], bg=CARD, fg=MUTED, font=small, width=14)
            lab.pack()
            fr.grid(row=i // 5, column=i % 5, padx=4, pady=4)
            for w in (fr, c, lab):
                w.bind("<Button-1>", lambda e, i=i: (win.destroy(), self.load_template(i)))
                for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                    w.bind(ev, wheel)
            thumbs.append(c)
        for w in (cv, inner):
            for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                w.bind(ev, wheel)

        def draw(i=0):
            if i >= len(thumbs) or not win.winfo_exists():
                return
            spec = template_spec(TEMPLATES[i])
            draw_piece(thumbs[i], make_piece(spec), 48, 48, 96 / 130, width=1)
            win.after(15, lambda: draw(i + 1))

        win.after(50, draw)

    # ---------- экспорт ----------
    def open_export(self):
        if not self.pat.holes():
            messagebox.showinfo("Нечего сохранять", "Сначала добавьте в узор хотя бы один элемент.")
            return
        piece = self.pat.piece(KERF)
        win = tk.Toplevel(self)
        win.title("Сохранить для станка")
        win.configure(bg=BG)
        win.resizable(False, False)
        sheet_var, qty_var, fmt_var = tk.StringVar(value=SHEET), tk.IntVar(value=4), tk.StringVar(value="svg")
        body = ttk.Frame(win, padding=14)
        body.pack()
        row = ttk.Frame(body)
        row.pack(fill="x")
        ttk.Label(row, text="Лист материала").pack(side="left")
        cb = ttk.Combobox(row, textvariable=sheet_var, values=list(SHEETS), state="readonly", width=22)
        cb.pack(side="right")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=6)
        ttk.Label(row, text="Штук на листе").pack(side="left")
        ttk.Spinbox(row, textvariable=qty_var, from_=1, to=24, width=6).pack(side="right")
        row = ttk.Frame(body)
        row.pack(fill="x")
        for text, val in (("SVG", "svg"), ("DXF", "dxf")):
            ttk.Radiobutton(row, text=text, value=val, variable=fmt_var, style="Seg.Toolbutton",
                            takefocus=False).pack(side="left", fill="x", expand=True)
        prev = tk.Canvas(body, width=380, height=270, bg=BG, highlightthickness=0)
        prev.pack(pady=10)
        summary = ttk.Label(body, text="", style="Muted.TLabel")
        summary.pack(anchor="w")

        def layout():
            try:
                qty = max(1, min(24, int(qty_var.get())))
            except (ValueError, tk.TclError):
                qty = 1
            pieces = [piece] * qty
            sheet = SHEETS[sheet_var.get()]
            return pieces, sheet, pack(pieces, sheet)

        def refresh(*_):
            prev.delete("all")
            pieces, sheet, sheets = layout()
            if sheets is None:
                summary.config(text="Деталь не помещается на этот лист", foreground=BAD)
                return
            k = min(376 / sheet[0], 266 / sheet[1])
            prev.create_rectangle(2, 2, 2 + sheet[0] * k, 2 + sheet[1] * k, fill="white", outline=LINE)
            for idx, dx, dy in sheets[0]:
                for pts in pieces[idx]["holes"] + [pieces[idx]["outer"]]:
                    flat = [v for x, y in pts for v in (2 + (x + dx) * k, 2 + (y + dy) * k)]
                    prev.create_line(flat + flat[:2], fill=CUTRED)
            summary.config(text=f"Листов: {len(sheets)}. Красный - рез: сначала вырезы, потом контур.", foreground=MUTED)

        def save():
            pieces, sheet, sheets = layout()
            if sheets is None:
                return
            path = filedialog.asksaveasfilename(parent=win, defaultextension="." + fmt_var.get(), initialfile="coaster",
                                                filetypes=[("SVG", "*.svg"), ("DXF", "*.dxf")])
            if not path:
                return
            base, dot, ext = path.rpartition(".")
            if not dot:
                base, ext = path, fmt_var.get()
            files = []
            try:
                for n, items in enumerate(sheets, 1):
                    name = f"{base}.{ext}" if len(sheets) == 1 else f"{base}_лист{n}.{ext}"
                    text = build_dxf(items, pieces, sheet) if ext.lower() == "dxf" else build_svg(items, pieces, sheet)
                    with open(name, "w", encoding="utf-8") as f:
                        f.write(text)
                    files.append(name)
            except OSError as err:
                messagebox.showerror("Не удалось сохранить", str(err), parent=win)
                return
            win.destroy()
            self.flash("Сохранено: " + ", ".join(files))

        ttk.Button(body, text="Сохранить", style="Dark.TButton", command=save).pack(fill="x")
        cb.bind("<<ComboboxSelected>>", refresh)
        qty_var.trace_add("write", refresh)
        refresh()


if __name__ == "__main__":
    App().mainloop()
