#!/usr/bin/env python3
"""'Day X until Brazil wins' v3 - retention build, on top of gen.py physics.

What v3 adds over series.py:
  * hook: frame 0 is zoomed in on a huge Brazil ball, camera pulls out to the arena in 0.75s
  * fewer, bigger flags (15-19 balls, r=35-38) and a 14% larger arena on screen
  * rival storyline: Argentina gets a sky-blue ring + label (comment wars)
  * near-miss call-outs ("SO CLOSE!") picked from the sim, best seed chosen per episode
  * slow-motion final with camera push-in, heartbeat, riser; impact freeze + boom on the last elimination
  * "NOOOO!" when Brazil loses the final duel
  * new end card (winner, Brazil's place, best, comment prompt, next day) + seamless loop crossfade

usage: series3.py OUT.mp4 --day N --place P [--mode ring|spikes|hole] [--rival-place K]
                  [--winner CODE] [--best B] [--cta TEXT] [--winline TEXT] [--tries N] [--preview]
Brazil's flag is put on the ball that finishes at --place (physics identical for every ball).
"""
import os, re, sys, json, math, random, argparse, wave, subprocess
import numpy as np
import skia
import gen
from gen import W, H, FPS, DT, CX, CY, C, text, ease_back, ease_out, TF_X, TF_B, SR, tone, noise

HERO, HERO_NAME = 'br', 'Brazil'
RIVAL, RIVAL_NAME = 'ar', 'Argentina'
GOLD, GREEN, SKY, RED, CYAN = (255, 215, 0), (0, 190, 90), (110, 195, 255), (255, 55, 85), (90, 220, 255)
WHITE = (255, 255, 255)
BR_COLS = [(0, 170, 70), (255, 223, 0), (30, 80, 200), (255, 255, 255), (255, 215, 0)]
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'series.json')
MODES = ['ring', 'spikes', 'hole']
OPTS = dict(n=(15, 19), n_hole=(14, 17), r_fn=lambda k: 38.0 if k <= 16 else 35.0, T=(12.8, 14.6), duel_hold=1.5)
DUR = (12.0, 17.0)

VS = 1.14              # world -> screen scale
VCX, VCY = CX, 1012.0  # arena centre on screen (kept left of the Shorts button column)
INTRO, Z0 = 0.75, 2.5  # intro pull-out
FREEZE, END_LEN, XFADE = 0.42, 2.75, 0.25
NAMES = dict(gen.COUNTRIES)


def smooth(u):
    u = max(0.0, min(1.0, u)); return u * u * (3 - 2 * u)


def finish_order(sim):
    place = {sim.winner: 1}
    for et, kind, d in sim.events:
        if kind == 'out':
            place[d['who']] = d['left'] + 1
    return place


# ───────────────────────── episode direction ─────────────────────────
def near_misses(sim, hi):
    """moments where the hero brushes the gap / a spike / the hole and survives -> [(t, margin_px)]"""
    r = sim.r; segs = []; cur = None
    death = sim.dead_t[hi] if sim.dead_t[hi] >= 0 else 1e9
    thr = r * (1.15 if sim.mode != 'hole' else 0.95)
    for st in sim.frames:
        if not st['alive'][hi]: break
        x, y = st['pos'][hi]; dx, dy = x - CX, y - CY; d = math.hypot(dx, dy); a = math.atan2(dy, dx)
        m = None
        if sim.mode == 'ring' and d + r > st['R'] - 11:
            da = abs((a - st['gap'] + math.pi) % (2 * math.pi) - math.pi)
            m = (da - (st['hw'] - 0.9 * r / st['R'])) * st['R']
        elif sim.mode == 'spikes' and d + r > st['R'] - 11:
            half = st['cov'] * math.pi / sim.arcs
            da = min(abs((a - (st['gap'] + k * 2 * math.pi / sim.arcs) + math.pi) % (2 * math.pi) - math.pi) for k in range(sim.arcs))
            m = (da - half) * st['R']
        elif sim.mode == 'hole':
            m = d - (st['hole'] + 0.35 * r)
        if m is not None and 0 < m < thr:
            if cur is None or m < cur[1]: cur = (st['t'], m)
        elif cur is not None:
            segs.append(cur); cur = None
    if cur is not None: segs.append(cur)
    segs = [s for s in segs if s[0] > 1.0 and s[0] < death - 1.0]
    segs.sort(key=lambda s: s[1])
    out = []
    for s in segs:
        if all(abs(s[0] - o[0]) > 1.6 for o in out): out.append(s)
        if len(out) == 3: break
    return sorted(out)


def cast(sim, rng, place, rival_place, winner_code):
    by_place = {p: i for i, p in finish_order(sim).items()}
    hi = by_place[place]
    ri = by_place.get(rival_place) if rival_place else None
    fixed = {hi: (HERO, HERO_NAME)}
    if ri is not None and ri != hi: fixed[ri] = (RIVAL, RIVAL_NAME)
    else: ri = None
    if winner_code and sim.winner not in fixed:
        fixed[sim.winner] = (winner_code, NAMES.get(winner_code, winner_code.upper()))
    used = {v[0] for v in fixed.values()}
    pool = [c for c in gen.COUNTRIES if c[0] not in used]; rng.shuffle(pool)
    labels, k = [], 0
    for i in range(sim.n):
        if i in fixed: labels.append(fixed[i])
        else: labels.append(pool[k]); k += 1
    sim.codes = [l[0] for l in labels]; sim.names = [l[1] for l in labels]
    return hi, ri


def finalize(sim):
    if getattr(sim, '_final', False): return sim
    sim.frames.append(dict(pos=sim.pos.copy(), alive=sim.alive.copy(), gap=sim.gap_ang, hw=sim.hw, R=sim.R, t=sim.t,
                           hole=getattr(sim, 'hole', 0), cov=getattr(sim, 'cov', 0)))
    sim._final = True
    return sim


def direct(mode, place, rival_place, seed0, tries):
    """simulate several candidates, keep the one with the best hero drama"""
    best = None
    for k in range(tries):
        seed = seed0 + k * 1013
        try:
            sim = finalize(gen.make_sim(mode, seed, OPTS, DUR))
        except RuntimeError:
            continue
        order = finish_order(sim)
        if place > sim.n or (rival_place and rival_place > sim.n): continue
        hi = next(i for i, p in order.items() if p == place)
        nm = near_misses(sim, hi)
        dur = len(sim.frames) * DT
        t_duel = next((et for et, kd, d in sim.events if kd == 'out' and d['left'] == 2), dur)
        duel = dur - t_duel
        score = 3 * len(nm) + (2 if nm and nm[0][0] < 5.5 else 0) - 0.35 * abs(dur - 14.0) + min(duel, 2.5)
        if place == 1:   # finale: the hero must survive a scare inside the final duel
            score += 4 * sum(1 for t_, m_ in nm if t_ > t_duel - 0.3) + min(duel, 3.2)
        if best is None or score > best[0]:
            best = (score, seed, sim, nm)
    return best


# ───────────────────────── drawing helpers ─────────────────────────
def measure(s, size, tf=TF_X):
    return skia.Font(tf, size).measureText(s)


def fit(s, size, maxw, tf=TF_B):
    w = measure(s, size, tf)
    return size if w <= maxw else size * maxw / w


def rich(c, art, s, x, y, size, color, stroke=8, tf=TF_X, maxw=None, alpha=1.0):
    """text with inline round flags: 'COMMENT {br} FOR LUCK'"""
    parts = [p for p in re.split(r'(\{[a-z]{2}\})', s) if p]
    def total(sz):
        return sum(sz * 1.02 if re.fullmatch(r'\{[a-z]{2}\}', p) else measure(p, sz, tf) for p in parts)
    if maxw and total(size) > maxw: size = size * maxw / total(size)
    x0 = x - total(size) / 2
    col = skia.Color(color[0], color[1], color[2], int(255 * alpha))
    for p in parts:
        if re.fullmatch(r'\{[a-z]{2}\}', p):
            img = art.flag(p[1:3], size * 0.46)
            c.drawImage(img, x0 + size * 0.51 - img.width() / 2, y - size * 0.36 - img.height() / 2,
                        skia.SamplingOptions(skia.FilterMode.kLinear), skia.Paint(Alphaf=alpha))
            x0 += size * 1.02
        else:
            text(c, p, x0, y, size, col, tf=tf, align='l', stroke=stroke, shadow=False)
            x0 += measure(p, size, tf)


def chip_w(label, size, icon):
    return measure(label, size) + (size * 1.05 + 10 if icon else 0) + 40


def chip(c, art, cx, cy, label, col, size=28, icon=None, alpha=235):
    tw = measure(label, size); iw = size * 1.05 if icon else 0; gap = 10 if icon else 0
    w = tw + iw + gap; h = size * 1.62
    c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(cx - w / 2 - 20, cy - h / 2, cx + w / 2 + 20, cy + h / 2), h / 2, h / 2),
                skia.Paint(Color=C(col, alpha), AntiAlias=True))
    x = cx - w / 2
    if icon:
        img = art.flag(icon, iw / 2)
        c.drawImage(img, x + iw / 2 - img.width() / 2, cy - img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
        x += iw + gap
    text(c, label, x, cy + size * 0.36, size, skia.ColorWHITE, tf=TF_X, align='l', shadow=False)


# ───────────────────────── renderer ─────────────────────────
class R3(gen.Renderer):
    def __init__(s, sim, ep, hi, ri, nm):
        super().__init__(sim)
        s.ep, s.hi, s.ri, s.nm = ep, hi, ri, list(nm)
        order = finish_order(sim)
        s.loser2 = next(i for i, p in order.items() if p == 2)
        s.hero_final = ep['place'] == 2          # hero LOST the final duel
        s.hero_win = ep['place'] == 1            # series finale: hero wins
        s.t_end = (len(sim.frames) - 1) * DT
        slow_len = 1.15 if s.hero_win else (0.95 if s.hero_final else 0.6)
        s.ts0 = s.t_end - slow_len
        s.tmap = s.build_tmap(rate=0.3)
        s.fz_len = 0.8 if s.hero_win else FREEZE
        s.nsim, s.nfz, s.nend = len(s.tmap), int(s.fz_len * FPS), int((3.7 if s.hero_win else END_LEN) * FPS)
        s.ntot = s.nsim + s.nfz + s.nend
        s.prev_ts = 0.0; s.dep = 0.0
        s.popups, s.sparts = [], []
        s.hero_out_t = None; s.rival_out_t = None
        s.frame0 = None
        s.slow_out = s.out_time(s.ts0)

    def build_tmap(s, rate):
        out, ts = [], 0.0
        while ts < s.t_end - 1e-9:
            out.append(ts)
            u = smooth((ts - (s.ts0 - 0.15)) / 0.15)
            ts += DT * (1 - (1 - rate) * u)
        out.append(s.t_end)
        return np.array(out)

    def out_time(s, ts):
        return float(np.interp(ts, s.tmap, np.arange(len(s.tmap)) * DT))

    def state_at(s, ts):
        fr = s.sim.frames; k = int(ts / DT + 1e-9)
        if k >= len(fr) - 1: return dict(fr[-1])
        u = ts / DT - k; a, b = fr[k], fr[k + 1]
        st = dict(a)
        st['pos'] = a['pos'] + (b['pos'] - a['pos']) * u
        st['gap'] = a['gap'] + ((b['gap'] - a['gap'] + math.pi) % (2 * math.pi) - math.pi) * u
        for key in ('hw', 'R', 'hole', 'cov', 't'): st[key] = a[key] + (b[key] - a[key]) * u
        return st

    # world <-> screen
    def camera(s, t, ts, st, phase):
        S, F, A = VS, np.array([CX, CY]), np.array([VCX, VCY])
        if t < INTRO:
            e = smooth((t - 0.12) / (INTRO - 0.12))
            hp = np.array(st['pos'][s.hi])
            S = VS * (Z0 + (1 - Z0) * e); F = hp + (F - hp) * e
            A0 = np.array([W / 2, VCY - 10]); A = A0 + (A - A0) * e
        k = smooth((ts - (s.ts0 - 0.15)) / 0.3)
        if k > 0:
            al = np.where(st['alive'])[0]
            if len(al):
                mid = st['pos'][al].mean(0)
                F = F + (mid - F) * 0.28 * k
            S = S * (1 + 0.10 * k)
        if phase == 'freeze':
            u = (t - s.nsim * DT) / s.fz_len
            S = S * (1 + 0.05 * (1 - u))
        return S, F, A

    def w2s(s, x, y):
        S, F, A = s.cam
        return (x - F[0]) * S + A[0], (y - F[1]) * S + A[1]

    def timeline(s, idx):
        if idx < s.nsim: return 'sim', float(s.tmap[idx])
        if idx < s.nsim + s.nfz: return 'freeze', s.t_end
        return 'end', s.t_end

    # events -> UI
    def process(s, ts, t):
        sim = s.sim
        verb = {'ring': 'IS OUT', 'spikes': 'SPIKED', 'hole': 'SWALLOWED'}[sim.mode]
        while s.ei < len(s.evq) and s.evq[s.ei][0] <= ts + 1e-9:
            et, kind, d = s.evq[s.ei]; s.ei += 1
            if kind == 'out':
                i = d['who']; col = (255, 80, 90) if d['how'] != 'escape' else (255, 230, 120)
                s.burst(d['x'], d['y'], col, 30 if d['how'] != 'swallow' else 14)
                s.count_pulse = t; s.shake = max(s.shake, 7)
                if i == s.hi:
                    s.hero_out_t = t
                    s.burst(d['x'], d['y'], GOLD, 40, 700); s.shake = 18
                    if not s.hero_final:
                        s.banner = (t, f"BRAZIL OUT AT #{s.ep['place']}", RED)
                elif i == s.ri:
                    s.rival_out_t = t
                    s.toasts.append((t, i, f"{sim.names[i].upper()} IS OUT!", SKY))
                else:
                    s.toasts.append((t, i, f"{sim.names[i].upper()} {verb}", None))
            elif kind == 'twist':
                s.banner = (t, d['text'], (255, 40, 90))
        while s.nm and s.nm[0][0] <= ts:
            nt, m = s.nm.pop(0)
            s.popups.append((t, ['SO CLOSE!', 'WHOA!', 'CLOSE ONE!'][len(s.popups) % 3]))

    def frame(s, idx):
        sim = s.sim; t = idx * DT
        phase, ts = s.timeline(idx)
        dts = ts - s.prev_ts if phase == 'sim' else (DT if phase == 'end' else 0.0)
        s.prev_ts = ts
        s.dep = ts if phase == 'sim' else s.dep + DT * (0.45 if phase == 'freeze' else 1.0)
        if phase == 'freeze': dts = DT * 0.3
        st = s.state_at(ts)
        s.process(ts, t)
        c = s.surf.getCanvas()
        c.drawImage(s.art.bg, 0, 0)
        S, F, A = s.camera(t, ts, st, phase)
        sx = sy = 0.0
        if s.shake > 0.3:
            sx = s.rng.uniform(-1, 1) * s.shake; sy = s.rng.uniform(-1, 1) * s.shake; s.shake *= 0.84
        s.cam = (S, F, A + np.array([sx, sy]))
        c.save(); c.translate(A[0] + sx, A[1] + sy); c.scale(S, S); c.translate(-F[0], -F[1])
        s.draw_arena(c, st, ts)
        s.draw_world_balls(c, st, ts)
        s.fx(c, dts)
        c.restore()
        if phase != 'end':
            s.draw_labels(c, st, t)
            s.draw_popups(c, st, t)
        if phase == 'sim' and ts > s.ts0 - 0.15:
            s.draw_slowmo(c, t)
        if phase != 'end':
            k = 1 - smooth((t - 0.12) / (INTRO - 0.12))
            sh = skia.GradientShader.MakeLinear([skia.Point(0, 0), skia.Point(0, 600)],
                                                [skia.Color(0, 0, 0, int(120 + 110 * k)), skia.Color(0, 0, 0, int(90 * k)), skia.Color(0, 0, 0, 0)], [0, 0.75, 1])
            c.drawRect(skia.Rect(0, 0, W, 600), skia.Paint(Shader=sh))
            s.draw_hud(c, st, t)
        if phase == 'freeze':
            s.draw_freeze(c, t - s.nsim * DT)
        if phase == 'end':
            (s.draw_end_win if s.hero_win else s.draw_end)(c, t - (s.nsim + s.nfz) * DT)
        arr = s.surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)
        if idx == 0: s.frame0 = arr.copy()
        nx = int(XFADE * FPS)
        if idx >= s.ntot - nx and s.frame0 is not None:
            a = (idx - (s.ntot - nx) + 1) / (nx + 1)
            arr = (arr.astype(np.float32) * (1 - a) + s.frame0.astype(np.float32) * a).astype(np.uint8)
        return arr

    def fx(s, c, dt):
        keep = []; p = skia.Paint(AntiAlias=True)
        for q in s.particles:
            q[0] += q[2] * dt; q[1] += q[3] * dt; f = 0.95 ** (dt / DT) if dt > 0 else 1; q[2] *= f; q[3] *= f; q[4] -= dt
            if q[4] > 0:
                p.setColor(C(q[5], int(255 * min(1, q[4] * 2)))); c.drawCircle(q[0], q[1], q[6] * min(1, q[4] * 2), p); keep.append(q)
        s.particles = keep

    def draw_world_balls(s, c, st, ts):
        sim = s.sim; r = sim.r
        pos, alive = st['pos'], st['alive']
        samp = skia.SamplingOptions(skia.FilterMode.kLinear)
        order = [i for i in range(sim.n) if i not in (s.hi, s.ri)] + [i for i in (s.ri, s.hi) if i is not None]
        for i in order:
            tr = s.trails[i]
            if alive[i]:
                if not tr or (tr[-1][0] - pos[i][0]) ** 2 + (tr[-1][1] - pos[i][1]) ** 2 > 4:
                    tr.append((pos[i][0], pos[i][1]))
                if len(tr) > 9: tr.pop(0)
                if len(tr) > 1:
                    tcol = GOLD if i == s.hi else (SKY if i == s.ri else WHITE)
                    ta = 120 if i == s.hi else 70
                    pp = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)
                    for k in range(1, len(tr)):
                        u = k / len(tr)
                        pp.setColor(C(tcol, int(ta * u))); pp.setStrokeWidth(r * 1.4 * u)
                        c.drawLine(tr[k - 1][0], tr[k - 1][1], tr[k][0], tr[k][1], pp)
                if i == s.hi:
                    pulse = 1 + 0.07 * math.sin(ts * 10)
                    c.drawCircle(pos[i][0], pos[i][1], (r + 9) * pulse, skia.Paint(Color=C(GOLD, 150), Style=skia.Paint.kStroke_Style,
                                 StrokeWidth=16, AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 9)))
                img = s.art.flag(sim.codes[i], r)
                c.drawImage(img, pos[i][0] - img.width() / 2, pos[i][1] - img.height() / 2, samp)
                if i == s.hi:
                    c.drawCircle(pos[i][0], pos[i][1], r + 4, skia.Paint(Color=C(GOLD), Style=skia.Paint.kStroke_Style, StrokeWidth=7, AntiAlias=True))
                elif i == s.ri:
                    c.drawCircle(pos[i][0], pos[i][1], r + 4, skia.Paint(Color=C(SKY), Style=skia.Paint.kStroke_Style, StrokeWidth=6, AntiAlias=True))
            elif sim.dead_t[i] >= 0 and s.dep - sim.dead_t[i] < 0.55 and tr:
                u = (s.dep - sim.dead_t[i]) / 0.55
                if sim.mode == 'hole':
                    x = CX + (tr[-1][0] - CX) * (1 - u); y = CY + (tr[-1][1] - CY) * (1 - u); rr = r * (1 - u)
                elif sim.mode == 'ring':
                    v = sim.exit_v[i]; x = tr[-1][0] + v[0] * (s.dep - sim.dead_t[i]); y = tr[-1][1] + v[1] * (s.dep - sim.dead_t[i]); rr = r * (1 - 0.3 * u)
                else:
                    x, y = tr[-1]; rr = r * (1 + 0.8 * u)
                if rr > 2:
                    img = s.art.flag(sim.codes[i], r)
                    c.save(); c.translate(x, y); c.scale(rr / r, rr / r)
                    c.drawImage(img, -img.width() / 2, -img.height() / 2, samp, skia.Paint(Alphaf=max(0, 1 - u))); c.restore()

    def draw_labels(s, c, st, t):
        S = s.cam[0]; r = s.sim.r
        zoom = min(1.6, (S / VS) ** 0.5)
        for i, name, col, size in ((s.ri, RIVAL_NAME.upper(), SKY, 30), (s.hi, HERO_NAME.upper(), GOLD, 40)):
            if i is None or not st['alive'][i]: continue
            x, y = s.w2s(*st['pos'][i]); rs = r * S
            ty = y - rs - 16
            below = t > INTRO and ty - 26 * zoom - size * zoom < 590
            if i == s.hi:
                tri = skia.Path()
                if below:
                    ty = y + rs + 16
                    tri.moveTo(x - 15 * zoom, ty + 16 * zoom); tri.lineTo(x + 15 * zoom, ty + 16 * zoom); tri.lineTo(x, ty); tri.close()
                else:
                    tri.moveTo(x - 15 * zoom, ty - 16 * zoom); tri.lineTo(x + 15 * zoom, ty - 16 * zoom); tri.lineTo(x, ty); tri.close()
                c.drawPath(tri, skia.Paint(Color=C(col), AntiAlias=True))
                c.drawPath(tri, skia.Paint(Color=skia.Color(0, 0, 0, 220), Style=skia.Paint.kStroke_Style, StrokeWidth=3, AntiAlias=True))
                ly = ty + 16 * zoom + size * zoom * 0.95 if below else ty - 26 * zoom
                text(c, name, x, ly, size * zoom, C(col), tf=TF_B, stroke=8, shadow=False)
            else:
                ly = y + rs + 8 + size * zoom * 0.9 if below else ty - 4
                text(c, name, x, ly, size * zoom, C(col), tf=TF_B, stroke=7, shadow=False)

    def draw_popups(s, c, st, t):
        if not st['alive'][s.hi]: return
        S = s.cam[0]; x, y = s.w2s(*st['pos'][s.hi]); rs = s.sim.r * S
        for t0, msg in s.popups:
            age = t - t0
            if age < 0 or age > 0.95: continue
            a = 1 if age < 0.7 else 1 - (age - 0.7) / 0.25
            sc = ease_back(min(1, age / 0.18))
            ring = skia.Paint(Color=C(RED, int(220 * (1 - age / 0.95))), Style=skia.Paint.kStroke_Style, StrokeWidth=6, AntiAlias=True)
            c.drawCircle(x, y, rs * (1.25 + 1.3 * age), ring)
            ty = y - rs - 98 - 40 * age
            if y - rs - 98 < 660: ty = y + rs + 118 + 40 * age
            c.save(); c.translate(x, ty); c.rotate(-5); c.scale(sc, sc)
            text(c, msg, 0, 0, 62, skia.Color(255, 230, 40, int(255 * a)), tf=TF_B, stroke=11, shadow=False)
            c.restore()

    def draw_slowmo(s, c, t):
        k = smooth((t - s.slow_out + 0.15) / 0.3)
        if k <= 0: return
        hb = 0.5 + 0.5 * math.cos(2 * math.pi * (t - s.slow_out) * 1.25)
        vig = skia.GradientShader.MakeRadial(skia.Point(W / 2, H / 2), 1150,
                                             [skia.Color(0, 0, 0, 0), skia.Color(150, 0, 20, int((90 + 70 * hb) * k))], [0.5, 1])
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Shader=vig))

    def draw_title(s, c, line2='UNTIL BRAZIL WINS', col2=None, scale2=1.0):
        day = s.ep['day']
        w = text(c, f"DAY {day}", W / 2, 222, 112, C(GOLD), stroke=12)
        fl = s.art.flag(HERO, 34)
        for x in (W / 2 - w / 2 - 58, W / 2 + w / 2 + 58):
            c.drawImage(fl, x - fl.width() / 2, 182 - fl.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
        text(c, line2, W / 2, 296, 62, col2 if col2 is not None else skia.ColorWHITE, stroke=10, scale=scale2)

    def draw_hud(s, c, st, t):
        sim, ep = s.sim, s.ep
        s.draw_title(c)
        # chips row
        chips = []
        if s.hero_out_t is not None and t >= s.hero_out_t:
            chips.append((f"BRAZIL FINISHED #{ep['place']}", RED, HERO))
        else:
            b = ep['best']
            chips.append((f"BEST SO FAR: #{b}" if b else 'FIRST TRY', GREEN, None))
        if s.ri is not None:
            chips.append(('RIVAL' if s.rival_out_t is None else 'RIVAL OUT', (40, 120, 210), RIVAL))
        ws = [chip_w(l, 29, ic) for l, _, ic in chips]; gap = 16
        x = W / 2 - (sum(ws) + gap * (len(ws) - 1)) / 2
        for (l, col, ic), w in zip(chips, ws):
            chip(c, s.art, x + w / 2, 342, l, col, 29, ic); x += w + gap
        # counter
        n = int(st['alive'].sum())
        u = t - s.count_pulse
        sc = 1 + 0.35 * max(0, 1 - u / 0.25)
        col = skia.Color(255, 60, 120) if (u < 0.25 or n <= 3) else skia.ColorWHITE
        text(c, str(n), W / 2, 466, 100, col, stroke=10, scale=sc)
        text(c, 'LEFT', W / 2, 498, 28, C(CYAN), tf=TF_X, shadow=False)
        # toast
        fresh = False
        if s.toasts:
            et, i, msg, tcol = s.toasts[-1]
            age = t - et
            if age < 1.2:
                fresh = age < 0.9
                a = 1 if age < 0.9 else 1 - (age - 0.9) / 0.3
                pop = ease_back(min(1, age / 0.2))
                img = s.art.flag(sim.codes[i], 21)
                f = skia.Font(TF_X, 38); w = f.measureText(msg) + 54; x0 = W / 2 - w / 2
                c.save(); c.translate(W / 2, 540); c.scale(pop, pop); c.translate(-W / 2, -540)
                bg = skia.Color(0, 0, 0, int(160 * a)) if tcol is None else C((30, 90, 170), int(230 * a))
                c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(x0 - 18, 510, x0 + w + 18, 570), 30, 30), skia.Paint(Color=bg, AntiAlias=True))
                c.drawImage(img, x0, 540 - img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear), skia.Paint(Alphaf=a))
                text(c, msg, x0 + 54, 554, 38, skia.Color(255, 255, 255, int(255 * a)), tf=TF_X, align='l', shadow=False)
                c.restore()
        ho = s.hero_out_t
        if (ho is not None and not s.hero_final and s.ri is not None and st['alive'][s.ri] and n > 2
                and 1.35 < t - ho < 3.2 and not fresh):
            age = t - ho - 1.35; pop = ease_back(min(1, age / 0.2))
            msg = 'ARGENTINA IS STILL IN...'
            f = skia.Font(TF_X, 40); w = f.measureText(msg) + 54; x0 = W / 2 - w / 2
            c.save(); c.translate(W / 2, 540); c.scale(pop, pop); c.translate(-W / 2, -540)
            c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(x0 - 18, 509, x0 + w + 18, 571), 31, 31), skia.Paint(Color=C((30, 90, 170), 235), AntiAlias=True))
            img = s.art.flag(RIVAL, 22)
            c.drawImage(img, x0, 540 - img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
            text(c, msg, x0 + 56, 555, 40, skia.ColorWHITE, tf=TF_X, align='l', shadow=False)
            c.restore(); fresh = True
        if n == 2 and not fresh:
            al = [i for i in range(sim.n) if st['alive'][i]]
            if s.hi in al: al = [s.hi] + [i for i in al if i != s.hi]
            msg = f"{sim.names[al[0]].upper()} VS {sim.names[al[1]].upper()}"
            sc2 = 1 + 0.05 * math.sin(t * 14)
            size = fit(msg, 42, 760, TF_X); f = skia.Font(TF_X, size); w = f.measureText(msg)
            c.save(); c.translate(W / 2, 540); c.scale(sc2, sc2)
            c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(-w / 2 - 26, -33, w / 2 + 26, 33), 33, 33), skia.Paint(Color=skia.Color(255, 40, 90, 240), AntiAlias=True))
            text(c, msg, 0, size * 0.36, size, skia.ColorWHITE, tf=TF_X, shadow=False)
            c.restore()
        # banner (twist / Brazil out)
        if s.banner and 0 <= t - s.banner[0] < 1.35:
            age = t - s.banner[0]; msg, bcol = s.banner[1], s.banner[2]
            a = 1 if age < 1.05 else 1 - (age - 1.05) / 0.3
            sl = ease_out(min(1, age / 0.18))
            c.save(); c.translate(W / 2 + (1 - sl) * -900, VCY + 40); c.rotate(-6)
            c.drawRect(skia.Rect(-640, -64, 640, 64), skia.Paint(Color=C(bcol, int(240 * a))))
            size = fit(msg, 76, 980)
            text(c, msg, 0, size * 0.36, size, skia.Color(255, 255, 255, int(255 * a)), stroke=0)
            c.restore()

    def draw_freeze(s, c, tt):
        fl = max(0, 1 - tt / 0.16)
        if fl > 0: c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(255, 255, 255, int(200 * fl))))
        if s.hero_win:
            if not getattr(s, '_won_burst', False):
                s._won_burst = True
                hx, hy = s.sim.frames[-1]['pos'][s.hi]
                for col in BR_COLS: s.burst(hx, hy, col, 22, 900)
            sc = ease_back(min(1, tt / 0.18)); j = s.rng.uniform(-4, 4)
            gl = 0.5 + 0.5 * math.sin(tt * 22)
            c.save(); c.translate(W / 2 + j, VCY - 10); c.rotate(-4); c.scale(sc, sc)
            f = skia.Font(TF_B, 172); w = f.measureText('FINALLY!')
            c.drawString('FINALLY!', -w / 2, 50, f, skia.Paint(Color=skia.Color(0, 200, 90, int(120 + 100 * gl)), AntiAlias=True,
                         MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 26)))
            text(c, 'FINALLY!', 0, 50, 172, C(GOLD), stroke=16)
            c.restore()
            if tt > 0.22:
                u = ease_back(min(1, (tt - 0.22) / 0.2))
                text(c, 'BRAZIL WINS!', W / 2, VCY + 150, 76, skia.ColorWHITE, stroke=11, scale=u)
        elif s.hero_final:
            sc = ease_back(min(1, tt / 0.16)); j = s.rng.uniform(-6, 6)
            c.save(); c.translate(W / 2 + j, VCY - 10); c.rotate(-4); c.scale(sc, sc)
            text(c, 'NOOOO!', 0, 50, 168, C(RED), stroke=16)
            c.restore()

    def draw_end(s, c, tt):
        sim, ep = s.sim, s.ep
        a = ease_out(tt / 0.2)
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(0, 0, 0, int(200 * a))))
        if tt < 0.02:
            for k in range(130):
                s.sparts.append([s.rng.uniform(80, W - 80), s.rng.uniform(380, 640), s.rng.uniform(-220, 220), s.rng.uniform(80, 520),
                                 s.rng.uniform(1.2, 2.2), s.rng.choice([GOLD, (255, 60, 120), CYAN, WHITE, SKY]), s.rng.uniform(5, 10)])
        ECX = 505
        wi = sim.winner
        ts_ = ease_back(min(1, tt / 0.3))
        # winner medal with crown + rays
        cy, R = 640, 96
        c.save(); c.translate(ECX, cy); c.rotate(tt * 40)
        rp = skia.Paint(Color=skia.Color(255, 215, 0, int(40 * a)), AntiAlias=True)
        for k in range(14):
            c.rotate(360 / 14); p = skia.Path(); p.moveTo(0, 0); p.lineTo(-40, -520); p.lineTo(40, -520); p.close(); c.drawPath(p, rp)
        c.restore()
        img = s.art.flag(sim.codes[wi], R)
        c.save(); c.translate(ECX, cy); c.scale(ts_, ts_)
        c.drawCircle(0, 0, R + 9, skia.Paint(Color=C(GOLD), AntiAlias=True))
        c.drawImage(img, -img.width() / 2, -img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
        k = R / 175; y0 = -R - 18 * k
        cr = skia.Path(); cr.moveTo(-95 * k, y0); cr.lineTo(-110 * k, y0 - 95 * k); cr.lineTo(-48 * k, y0 - 45 * k)
        cr.lineTo(0, y0 - 120 * k); cr.lineTo(48 * k, y0 - 45 * k); cr.lineTo(110 * k, y0 - 95 * k); cr.lineTo(95 * k, y0); cr.close()
        c.drawPath(cr, skia.Paint(Color=skia.Color(255, 200, 30), AntiAlias=True))
        c.drawPath(cr, skia.Paint(Color=skia.Color(140, 80, 0), Style=skia.Paint.kStroke_Style, StrokeWidth=4, AntiAlias=True))
        c.restore()
        wl = ep.get('winline') or f"{sim.names[wi].upper()} WINS"
        size = fit(wl, 72, 800)
        text(c, wl, ECX, 812, size, C(SKY) if wi == s.ri else skia.ColorWHITE, stroke=11, scale=ts_)
        u = ease_back(min(1, max(0, tt - 0.3) / 0.28))
        if u > 0:
            text(c, f"BRAZIL #{ep['place']}", ECX, 990, 138, C(RED), stroke=14, scale=u)
            if ep['place'] == 2: line, lc = 'SO CLOSE...', GOLD
            elif ep['new_best']: line, lc = 'NEW BEST!', (40, 230, 120)
            else: line, lc = f"BEST SO FAR: #{ep['best_after']}", WHITE
            text(c, line, ECX, 1072, 60, C(lc), tf=TF_B, stroke=9, scale=u)
        if tt > 0.6:
            al = min(1, (tt - 0.6) / 0.15)
            rich(c, s.art, ep['cta'], ECX, 1196, 54, CYAN, stroke=8, tf=TF_B, maxw=780, alpha=al)
            rich(c, s.art, f"SUBSCRIBE FOR DAY {ep['day'] + 1}", ECX, 1282, 50, GOLD, stroke=8, tf=TF_B, maxw=780, alpha=al)
        # confetti
        keep = []; p = skia.Paint(AntiAlias=True)
        for q in s.sparts:
            q[0] += q[2] * DT; q[1] += q[3] * DT; q[2] *= 0.96; q[3] = q[3] * 0.96 + 14; q[4] -= DT
            if q[4] > 0:
                p.setColor(C(q[5], int(255 * min(1, q[4] * 2)))); c.drawCircle(q[0], q[1], q[6], p); keep.append(q)
        s.sparts = keep
        s.draw_title(c)

    def draw_end_win(s, c, tt):
        """series finale end card: champion medal, 9-day journey, next-series CTA"""
        sim, ep = s.sim, s.ep
        a = ease_out(tt / 0.2)
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(0, 0, 0, int(205 * a))))
        if tt < 0.02:
            for k in range(170):
                s.sparts.append([s.rng.uniform(80, W - 80), s.rng.uniform(380, 680), s.rng.uniform(-260, 260), s.rng.uniform(60, 560),
                                 s.rng.uniform(1.4, 2.6), s.rng.choice(BR_COLS), s.rng.uniform(5, 11)])
        if 0.3 < tt < 3.2:   # confetti rain
            for k in range(2):
                s.sparts.append([s.rng.uniform(60, W - 140), 330, s.rng.uniform(-60, 60), s.rng.uniform(120, 300),
                                 s.rng.uniform(2.0, 3.2), s.rng.choice(BR_COLS), s.rng.uniform(4, 8)])
        ECX = 505
        # rays (green / yellow)
        cy, R = 612, 112
        c.save(); c.translate(ECX, cy); c.rotate(tt * 35)
        for k in range(16):
            c.rotate(360 / 16); p = skia.Path(); p.moveTo(0, 0); p.lineTo(-44, -560); p.lineTo(44, -560); p.close()
            col = (0, 200, 90) if k % 2 else (255, 223, 0)
            c.drawPath(p, skia.Paint(Color=C(col, int(46 * a)), AntiAlias=True))
        c.restore()
        ms = ease_back(min(1, tt / 0.3))
        img = s.art.flag(HERO, R)
        c.save(); c.translate(ECX, cy); c.scale(ms, ms)
        c.drawCircle(0, 0, R + 16, skia.Paint(Color=C(GOLD), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 20)))
        c.drawCircle(0, 0, R + 9, skia.Paint(Color=C(GOLD), AntiAlias=True))
        c.drawImage(img, -img.width() / 2, -img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
        k = R / 175; y0 = -R - 18 * k
        cr = skia.Path(); cr.moveTo(-95 * k, y0); cr.lineTo(-110 * k, y0 - 95 * k); cr.lineTo(-48 * k, y0 - 45 * k)
        cr.lineTo(0, y0 - 120 * k); cr.lineTo(48 * k, y0 - 45 * k); cr.lineTo(110 * k, y0 - 95 * k); cr.lineTo(95 * k, y0); cr.close()
        c.drawPath(cr, skia.Paint(Color=skia.Color(255, 200, 30), AntiAlias=True))
        c.drawPath(cr, skia.Paint(Color=skia.Color(140, 80, 0), Style=skia.Paint.kStroke_Style, StrokeWidth=4, AntiAlias=True))
        c.restore()
        # confetti behind the text
        keep = []; p = skia.Paint(AntiAlias=True)
        for q in s.sparts:
            q[0] += q[2] * DT; q[1] += q[3] * DT; q[2] *= 0.97; q[3] = q[3] * 0.97 + 12; q[4] -= DT
            if q[4] > 0:
                p.setColor(C(q[5], int(200 * min(1, q[4] * 2)))); c.drawCircle(q[0], q[1], q[6], p); keep.append(q)
        s.sparts = keep
        hs = ease_back(min(1, max(0, tt - 0.08) / 0.3))
        text(c, 'BRAZIL WINS!', ECX, 838, fit('BRAZIL WINS!', 100, 820), C(GOLD), stroke=12, scale=hs)
        if tt > 0.25:
            u = ease_back(min(1, (tt - 0.25) / 0.25))
            text(c, f"IT ONLY TOOK {ep['day']} DAYS", ECX, 912, 50, skia.ColorWHITE, tf=TF_B, stroke=9, scale=u)
        # the journey
        places = ep.get('journey') or []
        if places and tt > 0.4:
            text(c, 'THE JOURNEY', ECX, 990, 30, C(CYAN), tf=TF_X, shadow=False, stroke=6)
            n = len(places); sp = 84; rr0 = 30; y = 1056
            x0 = ECX - sp * (n - 1) / 2
            shown = sum(1 for kk in range(n) if tt > 0.45 + kk * 0.085)
            if shown > 1:
                c.drawLine(x0, y, x0 + sp * (shown - 1), y, skia.Paint(Color=skia.Color(255, 255, 255, 70), StrokeWidth=4, AntiAlias=True))
            for kk, p in enumerate(places):
                t0 = 0.45 + kk * 0.085
                u = ease_back(min(1, max(0, (tt - t0) / 0.2)))
                if u <= 0: continue
                col = GOLD if p == 1 else (205, 210, 220) if p == 2 else (215, 135, 60) if p == 3 else (255, 70, 90)
                x = x0 + kk * sp; rr = rr0 * (1.3 if p == 1 else 1.0) * u
                if p == 1:
                    c.drawCircle(x, y, rr + 14, skia.Paint(Color=C(GOLD, 150), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 12)))
                c.drawCircle(x, y, rr, skia.Paint(Color=skia.Color(18, 18, 32), AntiAlias=True))
                c.drawCircle(x, y, rr, skia.Paint(Color=C(col), Style=skia.Paint.kStroke_Style, StrokeWidth=5, AntiAlias=True))
                fs = 36 * u * (1.2 if p == 1 else 1.0)
                text(c, f"#{p}" if p == 1 else str(p), x, y + fs * 0.36, fs, C(col), tf=TF_B, shadow=False, stroke=0)
                text(c, f"D{kk + 1}", x, y + rr0 * 1.3 + 34, 22, skia.Color(190, 195, 210), tf=TF_X, shadow=False)
        if tt > 1.35:
            al = min(1, (tt - 1.35) / 0.15)
            rich(c, s.art, "WHO'S NEXT? COMMENT A COUNTRY", ECX, 1204, 52, CYAN, stroke=8, tf=TF_B, maxw=800, alpha=al)
            rich(c, s.art, 'SUBSCRIBE FOR THE NEXT SERIES', ECX, 1286, 48, GOLD, stroke=8, tf=TF_B, maxw=800, alpha=al)
        s.draw_title(c, 'BRAZIL WON!', skia.Color(60, 235, 120), scale2=ease_back(min(1, tt / 0.3)))


# ───────────────────────── audio ─────────────────────────
def build_audio3(rd, path):
    sim = rd.sim; total = rd.ntot / FPS
    buf = np.zeros(int(SR * (total + 2.0)), np.float32)
    def add(sig, t, g=1.0):
        i = int(t * SR)
        if i < 0 or i >= len(buf): return
        j = min(len(buf), i + len(sig)); buf[i:j] += sig[:j - i] * g
    o = rd.out_time
    mid = lambda n: 440 * 2 ** ((n - 69) / 12)
    prog = [[60, 64, 67, 72, 76], [55, 59, 62, 67, 71], [57, 60, 64, 69, 72], [53, 57, 60, 65, 69]]
    order = [0, 2, 1, 3, 4, 2, 3, 1]
    pop = noise(0.18, 0.5, 30, 0.35, 1)
    pop = pop + tone(220, 0.18, 0.35, 25, (1, 0.5)) * np.linspace(1, 0.2, len(pop)).astype(np.float32)
    hit = tone(1200, 0.05, 0.08, 70, (1,))
    t_fin = o(rd.t_end)
    nb = 0
    for et, kind, d in sim.events:
        to = o(et)
        if kind == 'bounce':
            ch = prog[(nb // 8) % 4]; note = ch[order[nb % 8]] + 12
            add(tone(mid(note), 0.32, 0.17, 9), to); nb += 1
        elif kind == 'hit':
            add(hit, to)
        elif kind == 'out':
            add(pop, to)
            if d['left'] <= 3: add(tone(mid(48), 0.4, 0.35, 8, (1, 0.6)), to)
            if d['who'] == rd.ri:   # rival out: cheeky ding-ding
                add(tone(mid(84), 0.35, 0.22, 7), to + 0.05); add(tone(mid(91), 0.5, 0.22, 6), to + 0.17)
        elif kind == 'twist':
            sw = np.arange(int(SR * 0.5)) / SR
            add((np.sin(2 * np.pi * (300 + 900 * sw / 0.5) * sw) * 0.18 * (1 - sw / 0.5)).astype(np.float32), to)
    # near-miss whooshes
    for nt, m in near_misses(sim, rd.hi):
        to = o(nt)
        wn = noise(0.45, 0.35, 0.0, 0.25, 11); e = np.sin(np.linspace(0, np.pi, len(wn))) ** 2
        add((wn * e).astype(np.float32), to - 0.25)
        tt = np.arange(int(SR * 0.3)) / SR
        add((np.sin(2 * np.pi * (500 + 1400 * tt / 0.3) * tt) * 0.12 * np.exp(-tt * 6)).astype(np.float32), to)
    # beat until slow-mo, tempo rising
    t, slow = 0.0, rd.slow_out - 0.1
    kick = tone(55, 0.25, 0.55, 14, (1, 0.2)); hat = noise(0.05, 0.12, 90, 0.95, 3)
    while t < slow:
        bpm = 116 + 34 * min(1, t / max(slow, 1))
        add(kick, t); add(hat, t + 30 / bpm)
        t += 60 / bpm
    # riser into slow-mo
    rl = 1.8; n = int(SR * rl); tt = np.arange(n) / SR
    rz = noise(rl, 0.22, 0.0, 0.6, 21) * (tt / rl) ** 2
    rs = np.sin(2 * np.pi * (180 * tt + 420 * tt ** 2 / rl)) * 0.10 * (tt / rl) ** 1.5
    add((rz + rs).astype(np.float32), rd.slow_out - rl)
    # whoosh-down + heartbeat + drone in slow-mo
    n = int(SR * 0.6); tt = np.arange(n) / SR
    add((np.sin(2 * np.pi * (700 * tt - 500 * tt ** 2)) * 0.12 * np.exp(-tt * 4)).astype(np.float32), rd.slow_out)
    thump = lambda f: tone(f, 0.22, 0.7, 16, (1, 0.3))
    hb = rd.slow_out + 0.05
    while hb < t_fin - 0.1:
        add(thump(52), hb); add(thump(46), hb + 0.19, 0.8); hb += 0.8
    dl = max(0.1, t_fin - rd.slow_out); n = int(SR * dl); tt = np.arange(n) / SR
    add(((np.sin(2 * np.pi * 55 * tt) + 0.5 * np.sin(2 * np.pi * 82.4 * tt)) * 0.10 * np.minimum(1, tt * 3)).astype(np.float32), rd.slow_out)
    # impact boom on the final elimination
    n = int(SR * 1.4); tt = np.arange(n) / SR
    boom = np.sin(2 * np.pi * (85 * tt - 18 * tt ** 2)) * np.exp(-tt * 2.6) * 0.75
    add(boom.astype(np.float32), t_fin); add(noise(0.45, 0.5, 8, 0.5, 31), t_fin)
    # Brazil out: sad trombone
    if rd.sim.dead_t[rd.hi] >= 0:
        t0 = o(rd.sim.dead_t[rd.hi]) + (0.35 if rd.hero_final else 0.12)
        for k, (f, dd) in enumerate([(392, .28), (370, .28), (349, .28), (330, .75)]):
            tt = np.arange(int(SR * dd)) / SR
            wob = 1 + (0.02 * np.sin(2 * np.pi * 6 * tt) if k == 3 else 0)
            sig = (np.sin(2 * np.pi * f * wob * tt) + 0.4 * np.sin(4 * np.pi * f * wob * tt)) * np.exp(-tt * 2.5) * 0.36
            add(sig.astype(np.float32), t0 + k * 0.3)
    # winner fanfare on the end card
    te = (rd.nsim + rd.nfz) * DT
    for k, nn in enumerate([60, 64, 67, 72, 76, 79, 84]):
        add(tone(mid(nn), 0.9, 0.2, 3.5), te + k * 0.055)
    add(noise(1.2, 0.12, 3, 0.9, 4), te)
    if rd.hero_win:
        # crowd roar from the winning moment through the end card
        cl = total - t_fin + 0.2; n = int(SR * cl); tt = np.arange(n) / SR
        env = np.minimum(1, tt / 0.35) * np.clip(1 - (tt - 1.6) / (cl - 1.6), 0.25, 1)
        roar = np.zeros(n, np.float32)
        for k in range(4):
            layer = noise(cl, 1.0, 0.0, 0.10 + 0.05 * k, 40 + k)
            am = 1 + 0.35 * np.sin(2 * np.pi * (2.3 + 1.7 * k) * tt + k)
            roar += layer[:n] * am.astype(np.float32)
        add((roar * env * 0.16).astype(np.float32), t_fin)
        # 'FINALLY' brass stab
        for nn in (48, 55, 60, 64, 67, 72):
            add(tone(mid(nn), 1.6, 0.075, 1.6, (1, 0.7, 0.45, 0.3, 0.18)), t_fin + 0.02)
        # samba groove on the end card (surdo + tamborim + shaker), 100 bpm
        per = 0.6; s16 = per / 4
        surdo = lambda g: tone(62, 0.5, 0.75 * g, 7, (1, 0.35))
        tam = tone(980, 0.06, 0.16, 60, (1, 0.4))
        tam[:int(SR * 0.05)] += noise(0.05, 0.10, 80, 0.95, 51)[:int(SR * 0.05)]
        shk = noise(0.06, 0.07, 70, 0.97, 52)
        pat = [1, 0, 1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0]
        tk, step = te + 0.45, 0
        while tk < total - 0.05:
            if step % 8 == 4: add(surdo(1.0), tk)
            elif step % 8 == 0: add(surdo(0.45), tk)
            if pat[step % 16]: add(tam, tk, 0.9 if step % 4 == 0 else 0.6)
            add(shk, tk, 0.8 if step % 2 else 0.5)
            tk += s16; step += 1
        # victory motif
        for k, (nn, dt_) in enumerate([(72, 0), (76, .15), (79, .3), (84, .45), (79, .75), (84, .9), (88, 1.2)]):
            add(tone(mid(nn), 0.5, 0.13, 5, (1, 0.5, 0.25)), te + 0.5 + dt_)
    per = 60 / 116; tk = total - per
    while tk > te + 0.7 and not rd.hero_win:
        add(kick, tk, 0.85); add(hat, tk + per / 2); tk -= per
    pl = total - (te + 0.6); n = int(SR * pl); tt = np.arange(n) / SR
    env = np.minimum(1, tt / 0.35) * np.minimum(1, (pl - tt) / 0.2 + 0.5)
    for nn in (60, 64, 67, 72):
        add((np.sin(2 * np.pi * mid(nn) * tt) * 0.045 * env).astype(np.float32), te + 0.6)
    buf = np.tanh(buf * 1.1)[:int(SR * total)]
    # loop: crossfade the tail into the head
    nx = int(SR * XFADE); ramp = np.linspace(0, 1, nx, dtype=np.float32)
    buf[-nx:] = buf[-nx:] * (1 - ramp) + buf[:nx] * ramp
    buf = buf / (np.abs(buf).max() + 1e-6) * 0.89
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((buf * 32767).astype(np.int16).tobytes())


# ───────────────────────── main ─────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--day', type=int, required=True); ap.add_argument('--place', type=int, required=True)
    ap.add_argument('--mode'); ap.add_argument('--rival-place', type=int, default=0); ap.add_argument('--winner')
    ap.add_argument('--best', type=int); ap.add_argument('--cta', default='COMMENT {br} FOR LUCK')
    ap.add_argument('--winline'); ap.add_argument('--tries', type=int, default=12); ap.add_argument('--seed', type=int)
    ap.add_argument('--preview', action='store_true')
    a = ap.parse_args()

    day = a.day
    mode = a.mode or MODES[(day - 1) % len(MODES)]
    seed0 = a.seed if a.seed is not None else day * 7919 + 13
    score, seed, sim, nm = direct(mode, a.place, a.rival_place, seed0, a.tries)
    rng = random.Random(seed)
    winner_code = RIVAL if a.rival_place == 1 else a.winner
    hi, ri = cast(sim, rng, a.place, a.rival_place, winner_code)
    best_before = a.best
    best_after = a.place if best_before is None else min(best_before, a.place)
    ep = dict(day=day, place=a.place, best=best_before, best_after=best_after,
              new_best=best_before is not None and a.place < best_before, cta=a.cta, winline=a.winline)
    if a.place == 1:
        try:
            hist = sorted(json.load(open(STATE))['history'], key=lambda h: h['day'])
            ep['journey'] = [h['place'] for h in hist if h['day'] < day] + [1]
        except Exception:
            ep['journey'] = [1]
    rd = R3(sim, ep, hi, ri, nm)
    total = rd.ntot / FPS
    meta = dict(day=day, mode=mode, seed=seed, n=sim.n, place=a.place, winner=sim.names[sim.winner],
                rival_place=a.rival_place or None, best=best_after, new_best=ep['new_best'], dur=round(total, 2),
                near_misses=[round(x[0], 2) for x in nm], score=round(score, 2), v=3)
    print(json.dumps(meta), flush=True)

    if a.preview:
        t_out = lambda ts: int(rd.out_time(ts) * FPS)
        picks = {0, 8, 20, 45, t_out(sim.T * 0.3), t_out(sim.T * 0.55), rd.nsim - 40, rd.nsim - 1, rd.nsim + 8,
                 rd.nsim + rd.nfz - 6, rd.nsim + rd.nfz + 50, rd.nsim + rd.nfz + 100, rd.ntot - 20, rd.ntot - 1}
        for nt, m in nm: picks.add(t_out(nt) + 10)
        if sim.dead_t[hi] >= 0: picks.add(t_out(sim.dead_t[hi]) + 18)
        for fi in range(rd.ntot):
            arr = rd.frame(fi)
            if fi in picks:
                skia.Image.fromarray(arr, colorType=skia.kRGBA_8888_ColorType).save(f"{a.out}_{fi:04d}.png")
        return

    wav = a.out + '.wav'
    build_audio3(rd, wav)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
           '-i', wav, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p', '-profile:v', 'high',
           '-g', '120', '-r', str(FPS), '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.84:level=disabled', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
           '-movflags', '+faststart', '-shortest', a.out]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(rd.ntot):
        pr.stdin.write(rd.frame(fi).tobytes())
    pr.stdin.close(); pr.wait(); os.remove(wav)
    json.dump(meta, open(a.out + '.json', 'w'))
    print('DONE', a.out, flush=True)


if __name__ == '__main__':
    main()
