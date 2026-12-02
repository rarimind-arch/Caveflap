#!/usr/bin/env python3
"""'Day X until Brazil wins' — series generator built on gen.py (same physics/render/audio).

usage: series.py OUT.mp4 [--mode ring|spikes|hole] [--place N] [--win]
                         [--add CODE --by @handle] [--day N] [--preview] [--dry]
State (day counter, best finish, history) lives in series.json next to this file.
Physics are identical for every ball, so Brazil's flag is assigned after the sim
to the ball that finishes at the chosen place.
"""
import sys, os, json, math, random, argparse, wave
import numpy as np
import skia
import gen
from gen import W, H, FPS, DT, CX, CY, C, text, ease_back, ease_out, TF_X

HERO, HERO_NAME = 'br', 'Brazil'
GOLD, GREEN = (255, 215, 0), (0, 200, 90)
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'series.json')
MODES = ['ring', 'spikes', 'hole']
VERB = {'ring': 'KNOCKED OUT', 'spikes': 'SPIKED', 'hole': 'SWALLOWED'}


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return dict(day=0, best=None, history=[])


def pick_place(rng, n, day):
    # story arc: early days finish low, #2 "so close" unlocks from ~day 6
    return max(max(2, 8 - day), _pick(rng, n))


def _pick(rng, n):
    # mostly late exits = tension + "so close" comments; sometimes an early flop
    r = rng.random()
    if r < 0.30: p = 2
    elif r < 0.55: p = 3
    elif r < 0.75: p = 4
    elif r < 0.90: p = rng.randint(5, 6)
    else: p = rng.randint(7, max(7, n - 2))
    return min(p, n)


def finish_order(sim):
    """place for each ball: winner=1, last eliminated=2, ..."""
    place = {sim.winner: 1}
    for et, kind, d in sim.events:
        if kind == 'out':
            place[d['who']] = d['left'] + 1
    return place


class SeriesRenderer(gen.Renderer):
    WIN_LEN = 2.6

    def __init__(s, sim, cfg):
        s.cfg = cfg
        super().__init__(sim)
        s.hi = cfg['hero_idx']
        s.out_t = sim.dead_t[s.hi] if sim.dead_t[s.hi] >= 0 else None

    def frame(s, fi):
        t = fi * DT
        end_t = len(s.sim.frames) * DT
        if s.out_t is not None and t >= s.out_t and not getattr(s, '_bn', False) and s.out_t < end_t - 0.6:
            s._bn = True
            s.banner = (s.out_t, f"BRAZIL OUT AT #{s.cfg['place']}")
            s.shake = 16
        if fi >= len(s.sim.frames):
            s.banner = None
        s.toasts = [(et, i, m.replace(' ESCAPED', ' IS OUT')) for et, i, m in s.toasts]
        return super().frame(fi)

    def draw_balls(s, c, st, fi, t):
        super().draw_balls(c, st, fi, t)
        if not st['alive'][s.hi] or fi >= len(s.sim.frames):
            return
        x, y = st['pos'][s.hi]; r = s.sim.r
        pulse = 1 + 0.06 * math.sin(t * 9)
        c.drawCircle(x, y, (r + 7) * pulse, skia.Paint(Color=C(GOLD), Style=skia.Paint.kStroke_Style,
                     StrokeWidth=6, AntiAlias=True))
        c.drawCircle(x, y, (r + 7) * pulse, skia.Paint(Color=C(GOLD, 140), Style=skia.Paint.kStroke_Style,
                     StrokeWidth=14, AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 8)))
        # pointer + label above the ball
        ty = y - r - 22
        tri = skia.Path(); tri.moveTo(x - 13, ty - 14); tri.lineTo(x + 13, ty - 14); tri.lineTo(x, ty); tri.close()
        c.drawPath(tri, skia.Paint(Color=C(GOLD), AntiAlias=True))
        text(c, 'BRAZIL', x, ty - 22, 34, C(GOLD), tf=TF_X, stroke=7, shadow=False)

    def draw_hud(s, c, st, fi, t):
        saved = gen.TITLES[s.sim.mode]
        gen.TITLES[s.sim.mode] = ('', '')
        super().draw_hud(c, st, fi, t)
        gen.TITLES[s.sim.mode] = saved
        text(c, f"DAY {s.cfg['day']}", W / 2, 262, 120, C(GOLD), stroke=12)
        text(c, 'UNTIL BRAZIL WINS', W / 2, 340, 66, skia.ColorWHITE, stroke=10)
        best = s.cfg['best_before']
        chip = f"BEST SO FAR: #{best}" if best else 'FIRST ATTEMPT'
        f = skia.Font(TF_X, 32); w = f.measureText(chip)
        c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(W / 2 - w / 2 - 22, 362, W / 2 + w / 2 + 22, 408), 23, 23),
                    skia.Paint(Color=C(GREEN, 230), AntiAlias=True))
        text(c, chip, W / 2, 396, 32, skia.ColorWHITE, tf=TF_X, shadow=False)

    def draw_winner(s, c, tt):
        sim, cfg = s.sim, s.cfg
        won = cfg['place'] == 1
        a = ease_out(tt / 0.2)
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(0, 0, 0, int(185 * a))))
        ts = ease_back(min(1, tt / 0.3))
        if won:
            s._rays(c, tt, 905, a)
            s._medal(c, HERO, 905, 175, ts, crown=True)
            text(c, 'BRAZIL WON!', W / 2, 640, 116, C(GOLD), stroke=12, scale=ts)
            text(c, f"AFTER {cfg['day']} DAYS", W / 2, 1195, 92, skia.ColorWHITE, stroke=12, scale=ts)
            if tt > 0.5:
                text(c, 'NEXT: A NEW COUNTRY', W / 2, 1290, 48, C((90, 220, 255)), tf=TF_X, stroke=7)
        else:
            wi = sim.winner
            text(c, 'WINNER', W / 2, 560, 64, C(GOLD), stroke=9, scale=ts)
            s._medal(c, sim.codes[wi], 690, 80, ts, crown=True)
            text(c, sim.names[wi].upper(), W / 2, 830, 66, skia.ColorWHITE, stroke=9, scale=ts)
            u = ease_back(min(1, max(0, tt - 0.35) / 0.3))
            if u > 0:
                text(c, f"BRAZIL: #{cfg['place']}", W / 2, 1010, 120, skia.Color(255, 70, 90), stroke=12, scale=u)
                nb = cfg['best_after']
                line = 'NEW BEST!' if cfg['new_best'] else f"BEST SO FAR: #{nb}"
                text(c, line, W / 2, 1090, 56, C(GREEN) if cfg['new_best'] else skia.ColorWHITE, tf=TF_X, stroke=8, scale=u)
            if tt > 0.9:
                text(c, f"DAY {cfg['day'] + 1} TOMORROW", W / 2, 1200, 58, C(GOLD), tf=TF_X, stroke=8)
                text(c, 'COMMENT A COUNTRY TO ADD', W / 2, 1268, 44, C((90, 220, 255)), tf=TF_X, stroke=7)
                if cfg.get('by'):
                    text(c, f"TODAY'S PICK BY {cfg['by']}", W / 2, 1330, 34, skia.Color(220, 220, 220), tf=TF_X, stroke=6)
        if tt < 0.05 and won:
            for k in range(160):
                s.particles.append([s.rng.uniform(80, W - 80), s.rng.uniform(200, 500), s.rng.uniform(-200, 200),
                                    s.rng.uniform(100, 600), s.rng.uniform(1.2, 2.2),
                                    s.rng.choice([GOLD, GREEN, (40, 90, 220), (255, 255, 255)]), s.rng.uniform(5, 10)])
        s.draw_fx(c)

    def _rays(s, c, tt, cy, a):
        c.save(); c.translate(W / 2, cy); c.rotate(tt * 40)
        rp = skia.Paint(Color=skia.Color(255, 215, 0, int(45 * a)), AntiAlias=True)
        for k in range(14):
            c.rotate(360 / 14); p = skia.Path(); p.moveTo(0, 0); p.lineTo(-70, -1100); p.lineTo(70, -1100); p.close(); c.drawPath(p, rp)
        c.restore()

    def _medal(s, c, code, cy, R, sc, crown=False):
        img = s.art.flag(code, R)
        c.save(); c.translate(W / 2, cy); c.scale(sc, sc)
        c.drawCircle(0, 0, R + 9, skia.Paint(Color=C(GOLD), AntiAlias=True))
        c.drawImage(img, -img.width() / 2, -img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
        if crown:
            k = R / 175; y0 = -R - 18 * k
            cr = skia.Path(); cr.moveTo(-95 * k, y0); cr.lineTo(-110 * k, y0 - 95 * k); cr.lineTo(-48 * k, y0 - 45 * k)
            cr.lineTo(0, y0 - 120 * k); cr.lineTo(48 * k, y0 - 45 * k); cr.lineTo(110 * k, y0 - 95 * k); cr.lineTo(95 * k, y0); cr.close()
            c.drawPath(cr, skia.Paint(Color=skia.Color(255, 200, 30), AntiAlias=True))
        c.restore()


def add_sad_trombone(wav, t0):
    with wave.open(wav) as w:
        sr = w.getframerate(); a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32767
    a = a.copy()
    for k, (f, d) in enumerate([(392, .28), (370, .28), (349, .28), (330, .7)]):
        st = t0 + 0.15 + k * 0.3; tt = np.arange(int(sr * d)) / sr
        wob = 1 + (0.02 * np.sin(2 * np.pi * 6 * tt) if k == 3 else 0)
        sig = (np.sin(2 * np.pi * f * wob * tt) + 0.4 * np.sin(4 * np.pi * f * wob * tt)) * np.exp(-tt * 2.5) * 0.35
        i = int(st * sr); j = min(len(a), i + len(sig)); a[i:j] += sig[:j - i]
    a = np.tanh(a); a = a / (np.abs(a).max() + 1e-6) * 0.89
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((a * 32767).astype(np.int16).tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--mode'); ap.add_argument('--place', type=int)
    ap.add_argument('--win', action='store_true'); ap.add_argument('--add'); ap.add_argument('--by')
    ap.add_argument('--day', type=int); ap.add_argument('--seed', type=int)
    ap.add_argument('--preview', action='store_true'); ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    state = load_state()
    day = a.day or state['day'] + 1
    seed = a.seed if a.seed is not None else day * 7919 + 13
    rng = random.Random(seed)
    mode = a.mode or MODES[(day - 1) % len(MODES)]

    sim = gen.make_sim(mode, seed)
    place = 1 if a.win else (a.place or pick_place(rng, sim.n, day))
    place = max(1, min(place, sim.n))
    order = finish_order(sim)
    hi = next(i for i, p in order.items() if p == place)

    # relabel: Brazil on the chosen ball, viewer pick guaranteed in, no Brazil duplicates
    pool = [c for c in gen.COUNTRIES if c[0] != HERO and c[0] != (a.add or '')]
    rng.shuffle(pool)
    labels = pool[:sim.n]
    if a.add:
        name = next((n for c, n in gen.COUNTRIES if c == a.add), a.add.upper())
        slot = rng.choice([i for i in range(sim.n) if i != hi])
        labels[slot] = (a.add, name)
    labels[hi] = (HERO, HERO_NAME)
    sim.codes = [l[0] for l in labels]; sim.names = [l[1] for l in labels]

    best_before = state['best']
    best_after = place if best_before is None else min(best_before, place)
    cfg = dict(day=day, place=place, hero_idx=hi, best_before=best_before, best_after=best_after,
               new_best=best_before is not None and place < best_before, by=a.by)

    rd = SeriesRenderer(sim, cfg)
    nsim = len(sim.frames); ntot = nsim + int(SeriesRenderer.WIN_LEN * FPS); total = ntot / FPS
    meta = dict(day=day, mode=mode, seed=seed, n=sim.n, place=place, winner=sim.names[sim.winner],
                best=best_after, new_best=cfg['new_best'], dur=round(total, 2), add=a.add, by=a.by)

    if a.preview:
        out_t = sim.dead_t[hi] if sim.dead_t[hi] >= 0 else nsim * DT
        picks = {0, int(nsim * 0.4), int(out_t * FPS) + 20, nsim - 30, nsim + 70, ntot - 1}
        for fi in range(ntot):
            arr = rd.frame(fi)
            if fi in picks:
                skia.Image.fromarray(arr, colorType=skia.kRGBA_8888_ColorType).save(f"{a.out}_{fi:04d}.png")
        print(json.dumps(meta)); return

    wav = a.out + '.wav'
    gen.build_audio(sim, total, wav)
    if sim.dead_t[hi] >= 0:
        add_sad_trombone(wav, float(sim.dead_t[hi]))
    import subprocess
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
           '-i', wav, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p', '-profile:v', 'high',
           '-g', '120', '-r', str(FPS), '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
           '-movflags', '+faststart', '-shortest', a.out]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(ntot):
        pr.stdin.write(rd.frame(fi).tobytes())
    pr.stdin.close(); pr.wait(); os.remove(wav)
    json.dump(meta, open(a.out + '.json', 'w'))
    if not a.dry:
        state['day'] = day; state['best'] = best_after; state['history'].append(meta)
        json.dump(state, open(STATE, 'w'), indent=1)
    print(json.dumps(meta))


if __name__ == '__main__':
    main()
