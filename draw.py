"""Numpy-only drawing of screens, paper and facade textures (no fake text, abstract shapes only)."""
import numpy as np


def srgb(c):
    return tuple(max(0.0, min(1.0, x)) ** (1 / 2.2) for x in c)


def _rect(a, x0, y0, x1, y1, c):
    a[max(0, y0):y1, max(0, x0):x1, :3] = c


def dashboard(rng, accent, dark=False, W=1280, H=800):
    a = np.ones((H, W, 4), np.float32)
    bg = (0.06, 0.08, 0.13) if dark else (0.94, 0.95, 0.97)
    card = (0.11, 0.14, 0.22) if dark else (1.0, 1.0, 1.0)
    mut = (0.45, 0.5, 0.6) if dark else (0.72, 0.75, 0.80)
    gold = srgb((0.9, 0.62, 0.15))
    ac = srgb(accent)
    ac = tuple(max(x, 0.25) for x in ac) if dark else ac
    a[:, :, :3] = bg
    _rect(a, 0, 0, W, 64, card)
    _rect(a, 30, 22, 170, 42, ac)
    for k in range(4):
        x = 40 + k * 300
        _rect(a, x, 96, x + 270, 232, card)
        _rect(a, x + 20, 118, x + 120, 134, mut)
        _rect(a, x + 20, 160, x + 20 + int(rng.uniform(90, 210)), 196, ac if k < 3 else gold)
    _rect(a, 40, 262, 820, 764, card)
    for i in range(10):
        h = int(70 + i * 36 + rng.uniform(0, 36))
        x = 84 + i * 70
        _rect(a, x, 734 - h, x + 44, 734, ac if i < 9 else gold)
    _rect(a, 850, 262, 1240, 508, card)
    prev = None
    for x in range(884, 1206):
        y = int(470 - (x - 884) * 0.55 + 14 * np.sin(x / 17.0) + rng.uniform(-3, 3))
        a[y - 3:y + 3, x, :3] = ac
    _rect(a, 850, 528, 1240, 764, card)
    for r in range(5):
        _rect(a, 880, 556 + r * 42, 880 + int(rng.uniform(110, 300)), 572 + r * 42, mut)
        _rect(a, 1180, 556 + r * 42, 1210, 572 + r * 42, gold if r == 0 else ac)
    return a


def contract_page(rng, W=1240, H=1754):
    a = np.ones((H, W, 4), np.float32)
    a[:, :, :3] = (0.97, 0.97, 0.95)
    _rect(a, 120, 120, 120 + 520, 160, (0.15, 0.15, 0.17))
    y = 240
    while y < 1500:
        if rng.random() < 0.14:
            y += 38
            continue
        w = int(rng.uniform(780, 1000)) if rng.random() < .8 else int(rng.uniform(300, 700))
        _rect(a, 120, y, 120 + w, y + 9, (0.35, 0.35, 0.38))
        y += 34
    _rect(a, 120, 1600, 520, 1603, (0.1, 0.1, 0.12))
    for x in range(160, 480):
        yy = int(1585 + 18 * np.sin(x / 11.0) * np.exp(-(x - 160) / 260.0))
        a[yy - 2:yy + 2, x, :3] = (0.05, 0.08, 0.35)
    return a


def facade(rng, tint=(0.55, 0.68, 0.76), W=256, H=333):
    """One curtain-wall bay (3.0 m x 3.9 m): colour image + roughness image."""
    col = np.ones((H, W, 4), np.float32)
    rough = np.ones((H, W, 4), np.float32)
    col[:, :, :3] = tint
    rough[:, :, :3] = 0.05
    fr = (0.12, 0.12, 0.13)
    for (x0, y0, x1, y1) in [(0, 0, W, 7), (0, 0, 7, H), (W - 7, 0, W, H), (0, H - 7, W, H), (0, int(H * .78), W, int(H * .78) + 34)]:
        col[y0:y1, x0:x1, :3] = fr
        rough[y0:y1, x0:x1, :3] = 0.55
    col[int(H * .30):int(H * .31), 7:W - 7, :3] = fr
    rough[int(H * .30):int(H * .31), 7:W - 7, :3] = 0.5
    return col, rough


def paper_flat(W=64, H=64):
    return np.ones((H, W, 4), np.float32)
