"""Deterministic plan for the 100 shots (no Blender needed to read this file)."""
import random

SCENES = ["laptop", "coffee_notebook", "coins", "contract", "chess", "skyscraper", "phone",
          "bulb", "stairs", "calculator", "gears", "paper_plane", "watch", "briefcase"]
LIGHTS = ["softbox", "rim", "hdri", "sun_blinds"]
COPY = ["right", "left", "none", "top", "right", "left", "none"]
ANGLES = ["three_quarter", "front", "high", "low", "three_quarter_r", "top", "macro_low"]
LENSES = [50, 70, 85, 100, 85, 70, 50]
FSTOPS = [2.8, 3.5, 4.5, 5.6, 3.5, 2.8, 4.5]
SURF = ["wood_dark", "marble", "wood_light", "concrete", "leather", "black_gloss", "white_gloss"]
WALLS = ["plaster", "paper", "concrete", "paper", "plaster"]
# (name, accent colour linear RGB, pastel paper colour linear RGB)
PALS = [
    ("navy",     (0.015, 0.045, 0.18), (0.80, 0.84, 0.92)),
    ("emerald",  (0.01, 0.26, 0.16),   (0.80, 0.90, 0.84)),
    ("burgundy", (0.24, 0.02, 0.05),   (0.92, 0.82, 0.80)),
    ("teal",     (0.0, 0.27, 0.30),    (0.78, 0.90, 0.90)),
    ("coral",    (0.80, 0.20, 0.09),   (0.95, 0.85, 0.78)),
    ("charcoal", (0.03, 0.03, 0.035),  (0.86, 0.86, 0.85)),
    ("royal",    (0.04, 0.10, 0.60),   (0.82, 0.86, 0.95)),
]


def build(total=100, seed=2026):
    shots = []
    n = len(SCENES)
    for i in range(total):
        sc = SCENES[i % n]
        v = i // n
        rng = random.Random(seed * 1000 + i)
        light = LIGHTS[(i + v) % 4]
        if sc == "skyscraper":
            light = "sky"
        shots.append(dict(
            idx=i + 1, scene=sc, variant=v, light=light,
            copy=COPY[(v + i) % len(COPY)] if sc != "skyscraper" else rng.choice(["none", "top"]),
            angle=ANGLES[(i * 3 + v) % len(ANGLES)],
            pal=(i + v * 2) % len(PALS),
            surface=SURF[(v * 3 + i) % len(SURF)],
            wall=WALLS[(i + v) % len(WALLS)],
            lens=LENSES[(i + v * 2) % len(LENSES)],
            fstop=FSTOPS[(i * 2 + v) % len(FSTOPS)],
            seed=rng.randrange(10**6),
        ))
    return shots


if __name__ == "__main__":
    for s in build(100):
        print(s["idx"], s["scene"], s["light"], s["copy"], s["surface"], s["angle"])
