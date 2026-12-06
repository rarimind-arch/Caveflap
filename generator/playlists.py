#!/usr/bin/env python3
"""Last Flag Standing - new playlists (Dec 2026), same look and pacing as the Brazil series.

  continent  CONTINENT WAR     4 continents x 4 flags in the ring, last continent standing
  absorb     EAT OR GET EATEN  bigger flag swallows smaller, last flag alive wins
  duel       RIVALRY DUEL      1v1 flag balls with spinning blades and HP bars
  pick       PICK ONE          pick a flag before it starts, first to escape every ring wins

usage: playlists.py SHOW OUT.mp4 [--ep N] [--seed S] [--tries K] [--preview]
Physics is identical for every ball; flags are assigned after the sim (same as the Brazil series).
"""
import os, sys, math, random, json, argparse, wave, subprocess
import numpy as np
import skia
import gen
from gen import W, H, FPS, DT, SUB, CX, CY, R0, C, text, ease_back, ease_out, TF_X, TF_B, SR, tone, noise
from series3 import smooth, measure, fit, rich, chip, chip_w, finish_order, near_misses, finalize

GOLD, GREEN, SKY, RED, CYAN, WHITE = (255, 215, 0), (0, 190, 90), (110, 195, 255), (255, 55, 85), (90, 220, 255), (255, 255, 255)
PINK = (255, 60, 120)
NAMES = dict(gen.COUNTRIES)
VS, VCX, VCY = 1.14, CX, 1012.0
ECX = 505                      # end-card centre, left of the Shorts button column
XFADE = 0.25
SAMP = skia.SamplingOptions(skia.FilterMode.kLinear)
gen.THEMES.update({
    'continent': dict(bg1=(8, 14, 34), bg2=(22, 12, 46), ring=(255, 215, 0), ring2=(255, 90, 120), acc=GOLD),
    'absorb':    dict(bg1=(5, 20, 22), bg2=(8, 32, 48), ring=(80, 255, 190), ring2=(255, 120, 60), acc=GOLD),
    'duel':      dict(bg1=(24, 8, 12), bg2=(44, 12, 24), ring=(255, 110, 80), ring2=(255, 225, 120), acc=GOLD),
    'pick':      dict(bg1=(6, 18, 30), bg2=(10, 40, 60), ring=(80, 220, 255), ring2=(255, 90, 200), acc=GOLD),
})


def mid(n):
    return 440 * 2 ** ((n - 69) / 12)


def make_art(sim, theme):
    art = gen.Art.__new__(gen.Art)
    art.sim, art.th, art.cache = sim, gen.THEMES[theme], {}
    art.bg = art.make_bg()
    return art


# ───────────────────────── drawing helpers ─────────────────────────
def crown(c, x, y, k, alpha=255):
    """crown whose base sits at y; k=1 -> 220 px wide"""
    cr = skia.Path(); cr.moveTo(x - 95 * k, y); cr.lineTo(x - 110 * k, y - 95 * k); cr.lineTo(x - 48 * k, y - 45 * k)
    cr.lineTo(x, y - 120 * k); cr.lineTo(x + 48 * k, y - 45 * k); cr.lineTo(x + 110 * k, y - 95 * k); cr.lineTo(x + 95 * k, y); cr.close()
    c.drawPath(cr, skia.Paint(Color=skia.Color(255, 200, 30, alpha), AntiAlias=True))
    c.drawPath(cr, skia.Paint(Color=skia.Color(140, 80, 0, alpha), Style=skia.Paint.kStroke_Style, StrokeWidth=max(2.0, 5 * k), AntiAlias=True))


def medal(c, art, code, x, y, R, sc=1.0, ring=GOLD, with_crown=True):
    img = art.flag(code, R)
    c.save(); c.translate(x, y); c.scale(sc, sc)
    c.drawCircle(0, 0, R + 16, skia.Paint(Color=C(ring), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 20)))
    c.drawCircle(0, 0, R + 9, skia.Paint(Color=C(ring), AntiAlias=True))
    c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP)
    if with_crown: crown(c, 0, -R - 18 * R / 175, R / 175)
    c.restore()


def rays(c, x, y, tt, a, cols=(GOLD,), n=14, wd=44, alpha=46, length=560):
    c.save(); c.translate(x, y); c.rotate(tt * 35)
    for k in range(n):
        c.rotate(360 / n); p = skia.Path(); p.moveTo(0, 0); p.lineTo(-wd, -length); p.lineTo(wd, -length); p.close()
        c.drawPath(p, skia.Paint(Color=C(cols[k % len(cols)], int(alpha * a)), AntiAlias=True))
    c.restore()


def pill_text(c, art, cx, cy, msg, bg, size=40, codes=(), alpha=1.0, maxw=900):
    """rounded pill with optional leading flags; returns width"""
    size = fit(msg, size, maxw - 60 - 50 * len(codes), TF_X)
    f = skia.Font(TF_X, size); tw = f.measureText(msg)
    fw = size * 1.15
    w = tw + fw * len(codes) + 46; h = size * 1.55
    x0 = cx - w / 2
    c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(x0, cy - h / 2, x0 + w, cy + h / 2), h / 2, h / 2), skia.Paint(Color=C(bg, int(235 * alpha)), AntiAlias=True))
    x = x0 + 23
    for code in codes:
        img = art.flag(code, size * 0.52)
        c.drawImage(img, x + fw / 2 - img.width() / 2 - 4, cy - img.height() / 2, SAMP, skia.Paint(Alphaf=alpha))
        x += fw
    text(c, msg, x, cy + size * 0.36, size, skia.Color(255, 255, 255, int(255 * alpha)), tf=TF_X, align='l', shadow=False)
    return w


def label(c, x, y, name, col, size, below=False, arrow=True):
    """name tag with a pointer triangle above (or below) a ball"""
    if arrow:
        tri = skia.Path()
        if below:
            tri.moveTo(x - 14, y + 15); tri.lineTo(x + 14, y + 15); tri.lineTo(x, y); tri.close()
        else:
            tri.moveTo(x - 14, y - 15); tri.lineTo(x + 14, y - 15); tri.lineTo(x, y); tri.close()
        c.drawPath(tri, skia.Paint(Color=C(col), AntiAlias=True))
        c.drawPath(tri, skia.Paint(Color=skia.Color(0, 0, 0, 220), Style=skia.Paint.kStroke_Style, StrokeWidth=3, AntiAlias=True))
    ly = y + 15 + size * 0.95 if below else y - 24
    text(c, name, x, ly, size, C(col), tf=TF_B, stroke=8, shadow=False)


# ───────────────────────── base renderer ─────────────────────────
class Base:
    theme = 'ring'
    slow_len, slow_rate, fz_len, end_len, pre_len = 0.9, 0.3, 0.55, 2.9, 0.0
    intro, z0 = 0.75, 2.2
    lerp_scalars = ('R', 't')
    lerp_arrays = ()
    angle_arrays = ()
    angle_scalars = ()
    roar = False

    def __init__(s, sim, ep):
        s.sim, s.ep = sim, ep
        s.art = make_art(sim, s.theme); s.th = s.art.th
        s.rng = random.Random(7)
        s.surf = skia.Surface(W, H)
        s.particles, s.sparts, s.popups, s.toasts, s.floats, s.shards = [], [], [], [], [], []
        s.shake = 0.0; s.banner = None; s.count_pulse = -9.0
        s.evq = sorted(sim.events, key=lambda e: e[0]); s.ei = 0
        s.trails = {i: [] for i in range(sim.n)}
        s.frame0 = None
        s.t_end = (len(sim.frames) - 1) * DT
        s.ts0 = s.t_end - s.slow_len
        s.tmap = s.build_tmap()
        s.npre = int(round(s.pre_len * FPS))
        s.nsim, s.nfz, s.nend = len(s.tmap), int(s.fz_len * FPS), int(s.end_len * FPS)
        s.ntot = s.npre + s.nsim + s.nfz + s.nend
        s.t_sim0 = s.npre * DT
        s.t_fz0 = (s.npre + s.nsim) * DT
        s.t_end0 = (s.npre + s.nsim + s.nfz) * DT
        s.prev_ts = 0.0; s.dep = 0.0
        s.slow_out = s.out_time(s.ts0)

    # time
    def build_tmap(s):
        out, ts = [], 0.0
        while ts < s.t_end - 1e-9:
            out.append(ts)
            u = smooth((ts - (s.ts0 - 0.15)) / 0.15)
            ts += DT * (1 - (1 - s.slow_rate) * u)
        out.append(s.t_end)
        return np.array(out)

    def out_time(s, ts):
        return s.pre_len + float(np.interp(ts, s.tmap, np.arange(len(s.tmap)) * DT))

    def timeline(s, idx):
        if idx < s.npre: return 'pre', 0.0
        k = idx - s.npre
        if k < s.nsim: return 'sim', float(s.tmap[k])
        if k < s.nsim + s.nfz: return 'freeze', s.t_end
        return 'end', s.t_end

    def state_at(s, ts):
        fr = s.sim.frames; k = int(ts / DT + 1e-9)
        if k >= len(fr) - 1: return dict(fr[-1])
        u = ts / DT - k; a, b = fr[k], fr[k + 1]
        st = dict(a)
        st['pos'] = a['pos'] + (b['pos'] - a['pos']) * u
        for key in s.lerp_scalars:
            if key in a: st[key] = a[key] + (b[key] - a[key]) * u
        for key in s.lerp_arrays:
            if key in a: st[key] = a[key] + (b[key] - a[key]) * u
        for key in s.angle_scalars:
            if key in a: st[key] = a[key] + ((b[key] - a[key] + math.pi) % (2 * math.pi) - math.pi) * u
        for key in s.angle_arrays:
            if key in a: st[key] = a[key] + ((b[key] - a[key] + np.pi) % (2 * np.pi) - np.pi) * u
        return st

    # camera
    def focus(s, st):
        return np.array([CX, CY])

    def camera(s, t, ts, st, phase):
        S, F, A = VS, np.array([CX, CY]), np.array([VCX, VCY])
        ti = t - s.t_sim0
        if s.intro > 0 and ti < s.intro:
            e = smooth((ti - 0.12) / (s.intro - 0.12))
            fp = s.focus(st)
            S = VS * (s.z0 + (1 - s.z0) * e); F = fp + (F - fp) * e
            A0 = np.array([W / 2, VCY - 10]); A = A0 + (A - A0) * e
        k = smooth((ts - (s.ts0 - 0.15)) / 0.3)
        if k > 0 and phase != 'pre':
            al = np.where(st['alive'])[0]
            if len(al):
                m = st['pos'][al].mean(0)
                F = F + (m - F) * 0.28 * k
            S = S * (1 + 0.10 * k)
        if phase == 'freeze':
            u = (t - s.t_fz0) / s.fz_len
            S = S * (1 + 0.05 * (1 - u))
        return S, F, A

    def w2s(s, x, y):
        S, F, A = s.cam
        return (x - F[0]) * S + A[0], (y - F[1]) * S + A[1]

    # events
    def process(s, ts, t):
        while s.ei < len(s.evq) and s.evq[s.ei][0] <= ts + 1e-9:
            et, kind, d = s.evq[s.ei]; s.ei += 1
            s.on_event(et, kind, d, t)

    def on_event(s, et, kind, d, t):
        if kind == 'twist':
            s.banner = (t, d['text'], (255, 40, 90))

    def burst(s, x, y, col, n=26, spd=520):
        for _ in range(n):
            a = s.rng.uniform(0, 6.283); v = s.rng.uniform(0.3, 1) * spd
            s.particles.append([x, y, math.cos(a) * v, math.sin(a) * v, s.rng.uniform(0.5, 0.95), col, s.rng.uniform(4, 9)])

    def fx(s, c, dt):
        keep = []; p = skia.Paint(AntiAlias=True)
        f = 0.95 ** (dt / DT) if dt > 0 else 1
        for q in s.particles:
            q[0] += q[2] * dt; q[1] += q[3] * dt; q[2] *= f; q[3] *= f; q[4] -= dt
            if q[4] > 0:
                p.setColor(C(q[5], int(255 * min(1, q[4] * 2)))); c.drawCircle(q[0], q[1], q[6] * min(1, q[4] * 2), p); keep.append(q)
        s.particles = keep
        keep = []
        for q in s.shards:
            q[0] += q[2] * dt; q[1] += q[3] * dt; q[3] += 900 * dt; q[4] -= dt; q[5] += q[6] * dt
            if q[4] > 0:
                p.setColor(C(q[7], int(255 * min(1, q[4] * 1.5))))
                c.save(); c.translate(q[0], q[1]); c.rotate(math.degrees(q[5])); c.drawRect(skia.Rect(-11, -4, 11, 4), p); c.restore(); keep.append(q)
        s.shards = keep

    # main compositor
    def frame(s, idx):
        t = idx * DT
        phase, ts = s.timeline(idx)
        if phase == 'sim':
            dts = ts - s.prev_ts
        elif phase == 'freeze':
            dts = DT * 0.3
        elif phase == 'end':
            dts = DT
        else:
            dts = 0.0
        s.prev_ts = ts if phase == 'sim' else s.prev_ts
        s.dep = ts if phase in ('sim', 'pre') else s.dep + DT * (0.45 if phase == 'freeze' else 1.0)
        st = s.state_at(ts)
        if phase != 'pre': s.process(ts, t)
        c = s.surf.getCanvas()
        c.drawImage(s.art.bg, 0, 0)
        S, F, A = s.camera(t, ts, st, phase)
        sx = sy = 0.0
        if s.shake > 0.3:
            sx = s.rng.uniform(-1, 1) * s.shake; sy = s.rng.uniform(-1, 1) * s.shake; s.shake *= 0.84
        s.cam = (S, F, A + np.array([sx, sy]))
        s.phase = phase
        c.save(); c.translate(A[0] + sx, A[1] + sy); c.scale(S, S); c.translate(-F[0], -F[1])
        s.draw_arena(c, st, ts, t)
        s.draw_balls(c, st, ts, t, dts)
        s.fx(c, dts)
        c.restore()
        if phase in ('sim', 'freeze'):
            s.draw_labels(c, st, t)
            s.draw_popups(c, st, t)
        if phase == 'sim' and ts > s.ts0 - 0.15:
            s.draw_slowmo(c, t)
        if phase != 'end':
            k = 1 - smooth((t - s.t_sim0 - 0.12) / 0.63) if s.intro > 0 else 0
            sh = skia.GradientShader.MakeLinear([skia.Point(0, 0), skia.Point(0, 600)],
                                                [skia.Color(0, 0, 0, int(120 + 110 * k)), skia.Color(0, 0, 0, int(90 * k)), skia.Color(0, 0, 0, 0)], [0, 0.75, 1])
            c.drawRect(skia.Rect(0, 0, W, 600), skia.Paint(Shader=sh))
            if phase != 'pre': s.draw_hud(c, st, t)
        if phase == 'pre': s.draw_pre(c, t)
        if phase == 'freeze': s.draw_freeze(c, t - s.t_fz0)
        if phase == 'end': s.draw_end(c, t - s.t_end0)
        arr = s.surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)
        if idx == 0: s.frame0 = arr.copy()
        nx = int(XFADE * FPS)
        if idx >= s.ntot - nx and s.frame0 is not None:
            a = (idx - (s.ntot - nx) + 1) / (nx + 1)
            arr = (arr.astype(np.float32) * (1 - a) + s.frame0.astype(np.float32) * a).astype(np.uint8)
        return arr

    # default layers
    def draw_arena(s, c, st, ts, t):
        gen.Renderer.draw_arena(s, c, st, ts)

    def draw_balls(s, c, st, ts, t, dts):
        pass

    def draw_labels(s, c, st, t):
        pass

    def draw_popups(s, c, st, t):
        pass

    def draw_pre(s, c, t):
        pass

    def draw_slowmo(s, c, t):
        k = smooth((t - s.slow_out + 0.15) / 0.3)
        if k <= 0: return
        hb = 0.5 + 0.5 * math.cos(2 * math.pi * (t - s.slow_out) * 1.25)
        vig = skia.GradientShader.MakeRadial(skia.Point(W / 2, H / 2), 1150,
                                             [skia.Color(0, 0, 0, 0), skia.Color(150, 0, 20, int((90 + 70 * hb) * k))], [0.5, 1])
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Shader=vig))

    def draw_title(s, c, l1, l2, c1=GOLD, c2=WHITE, sc2=1.0):
        text(c, l1, W / 2, 214, fit(l1, 104, 940, TF_B), C(c1), stroke=12)
        text(c, l2, W / 2, 284, fit(l2, 54, 900, TF_B), C(c2), stroke=10, scale=sc2)

    def draw_counter(s, c, n, t, lab='LEFT', y=466):
        u = t - s.count_pulse
        sc = 1 + 0.35 * max(0, 1 - u / 0.25)
        col = skia.Color(255, 60, 120) if (u < 0.25 or n <= 3) else skia.ColorWHITE
        text(c, str(n), W / 2, y, 100, col, stroke=10, scale=sc)
        text(c, lab, W / 2, y + 32, 28, C(CYAN), tf=TF_X, shadow=False)

    def draw_toast(c_self, c, t, y=540):
        """latest toast: (t0, codes, msg, bg) ; returns True if a toast is showing"""
        s = c_self
        live = [q for q in s.toasts if q[0] <= t]
        if not live: return False
        t0, codes, msg, bg = live[-1]
        age = t - t0
        if age >= 1.2: return False
        a = 1 if age < 0.9 else 1 - (age - 0.9) / 0.3
        pop = ease_back(min(1, age / 0.2))
        c.save(); c.translate(W / 2, y); c.scale(pop, pop); c.translate(-W / 2, -y)
        pill_text(c, s.art, W / 2, y, msg, bg if bg else (10, 10, 16), 38, codes, alpha=a)
        c.restore()
        return age < 0.9

    def draw_banner(s, c, t, y=None):
        if not s.banner or not (0 <= t - s.banner[0] < 1.35): return
        age = t - s.banner[0]; msg, bcol = s.banner[1], s.banner[2]
        a = 1 if age < 1.05 else 1 - (age - 1.05) / 0.3
        sl = ease_out(min(1, age / 0.18))
        c.save(); c.translate(W / 2 + (1 - sl) * -900, (y or VCY + 40)); c.rotate(-6)
        c.drawRect(skia.Rect(-640, -64, 640, 64), skia.Paint(Color=C(bcol, int(240 * a))))
        size = fit(msg, 76, 980)
        text(c, msg, 0, size * 0.36, size, skia.Color(255, 255, 255, int(255 * a)), stroke=0)
        c.restore()

    def freeze_text(s, c, tt, msg, col, sub=None, glow=None):
        fl = max(0, 1 - tt / 0.16)
        if fl > 0: c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(255, 255, 255, int(200 * fl))))
        sc = ease_back(min(1, tt / 0.18)); j = s.rng.uniform(-4, 4)
        size = fit(msg, 168, 900, TF_B)
        c.save(); c.translate(W / 2 + j, VCY - 10); c.rotate(-4); c.scale(sc, sc)
        if glow:
            f = skia.Font(TF_B, size); w = f.measureText(msg)
            c.drawString(msg, -w / 2, 50, f, skia.Paint(Color=C(glow, 190), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 26)))
        text(c, msg, 0, 50, size, C(col), stroke=16)
        c.restore()
        if sub and tt > 0.2:
            u = ease_back(min(1, (tt - 0.2) / 0.2))
            text(c, sub, W / 2, VCY + 150, fit(sub, 72, 880), skia.ColorWHITE, stroke=11, scale=u)

    def confetti(s, c, cols, burst_n=150, rain=2, tt=0.0, y0=380, y1=680):
        if tt < 0.02:
            for k in range(burst_n):
                s.sparts.append([s.rng.uniform(80, W - 80), s.rng.uniform(y0, y1), s.rng.uniform(-260, 260), s.rng.uniform(60, 560),
                                 s.rng.uniform(1.4, 2.6), s.rng.choice(cols), s.rng.uniform(5, 11)])
        if 0.3 < tt < s.end_len - 0.5:
            for k in range(rain):
                s.sparts.append([s.rng.uniform(60, W - 140), 330, s.rng.uniform(-60, 60), s.rng.uniform(120, 300),
                                 s.rng.uniform(2.0, 3.2), s.rng.choice(cols), s.rng.uniform(4, 8)])
        keep = []; p = skia.Paint(AntiAlias=True)
        for q in s.sparts:
            q[0] += q[2] * DT; q[1] += q[3] * DT; q[2] *= 0.97; q[3] = q[3] * 0.97 + 12; q[4] -= DT
            if q[4] > 0:
                p.setColor(C(q[5], int(200 * min(1, q[4] * 2)))); c.drawCircle(q[0], q[1], q[6], p); keep.append(q)
        s.sparts = keep

    def end_bg(s, c, tt):
        a = ease_out(tt / 0.2)
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(0, 0, 0, int(205 * a))))
        return a

    def cta(s, c, tt, l1, l2, t0=0.9):
        if tt > t0:
            al = min(1, (tt - t0) / 0.15)
            rich(c, s.art, l1, ECX, 1210, 52, CYAN, stroke=8, tf=TF_B, maxw=800, alpha=al)
            rich(c, s.art, l2, ECX, 1290, 48, GOLD, stroke=8, tf=TF_B, maxw=800, alpha=al)

    # audio hooks
    def sfx(s, add, o):
        pass


# ───────────────────────── audio bed ─────────────────────────
KICK = None


def build_audio(rd, path):
    total = rd.ntot / FPS
    buf = np.zeros(int(SR * (total + 2.0)), np.float32)

    def add(sig, t, g=1.0):
        i = int(t * SR)
        if i < 0 or i >= len(buf): return
        j = min(len(buf), i + len(sig)); buf[i:j] += sig[:j - i] * g
    o = rd.out_time
    rd.sfx(add, o)
    t_fin = o(rd.t_end)
    kick = tone(55, 0.25, 0.55, 14, (1, 0.2)); hat = noise(0.05, 0.12, 90, 0.95, 3)
    t, slow = rd.t_sim0, rd.slow_out - 0.1
    while t < slow:
        bpm = 116 + 34 * min(1, (t - rd.t_sim0) / max(slow - rd.t_sim0, 1))
        add(kick, t); add(hat, t + 30 / bpm)
        t += 60 / bpm
    rl = 1.8; n = int(SR * rl); tt = np.arange(n) / SR
    rz = noise(rl, 0.22, 0.0, 0.6, 21) * (tt / rl) ** 2
    rs = np.sin(2 * np.pi * (180 * tt + 420 * tt ** 2 / rl)) * 0.10 * (tt / rl) ** 1.5
    add((rz + rs).astype(np.float32), rd.slow_out - rl)
    n = int(SR * 0.6); tt = np.arange(n) / SR
    add((np.sin(2 * np.pi * (700 * tt - 500 * tt ** 2)) * 0.12 * np.exp(-tt * 4)).astype(np.float32), rd.slow_out)
    thump = lambda f: tone(f, 0.22, 0.7, 16, (1, 0.3))
    hb = rd.slow_out + 0.05
    while hb < t_fin - 0.1:
        add(thump(52), hb); add(thump(46), hb + 0.19, 0.8); hb += 0.8
    dl = max(0.1, t_fin - rd.slow_out); n = int(SR * dl); tt = np.arange(n) / SR
    add(((np.sin(2 * np.pi * 55 * tt) + 0.5 * np.sin(2 * np.pi * 82.4 * tt)) * 0.10 * np.minimum(1, tt * 3)).astype(np.float32), rd.slow_out)
    n = int(SR * 1.4); tt = np.arange(n) / SR
    boom = np.sin(2 * np.pi * (85 * tt - 18 * tt ** 2)) * np.exp(-tt * 2.6) * 0.75
    add(boom.astype(np.float32), t_fin); add(noise(0.45, 0.5, 8, 0.5, 31), t_fin)
    if rd.roar:
        cl = total - t_fin + 0.2; n = int(SR * cl); tt = np.arange(n) / SR
        env = np.minimum(1, tt / 0.35) * np.clip(1 - (tt - 1.6) / max(cl - 1.6, 0.1), 0.25, 1)
        roar = np.zeros(n, np.float32)
        for k in range(4):
            layer = noise(cl, 1.0, 0.0, 0.10 + 0.05 * k, 40 + k)
            am = 1 + 0.35 * np.sin(2 * np.pi * (2.3 + 1.7 * k) * tt + k)
            roar += layer[:n] * am.astype(np.float32)
        add((roar * env * 0.13).astype(np.float32), t_fin)
    te = rd.t_end0
    for k, nn in enumerate([60, 64, 67, 72, 76, 79, 84]):
        add(tone(mid(nn), 0.9, 0.2, 3.5), te + k * 0.055)
    add(noise(1.2, 0.12, 3, 0.9, 4), te)
    per = 60 / 116; tk = total - per
    while tk > te + 0.7:
        add(kick, tk, 0.85); add(hat, tk + per / 2); tk -= per
    pl = total - (te + 0.6); n = int(SR * pl); tt = np.arange(n) / SR
    env = np.minimum(1, tt / 0.35) * np.minimum(1, (pl - tt) / 0.2 + 0.5)
    for nn in (60, 64, 67, 72):
        add((np.sin(2 * np.pi * mid(nn) * tt) * 0.045 * env).astype(np.float32), te + 0.6)
    buf = np.tanh(buf * 1.1)[:int(SR * total)]
    nx = int(SR * XFADE); ramp = np.linspace(0, 1, nx, dtype=np.float32)
    buf[-nx:] = buf[-nx:] * (1 - ramp) + buf[:nx] * ramp
    buf = buf / (np.abs(buf).max() + 1e-6) * 0.89
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((buf * 32767).astype(np.int16).tobytes())


def bounce_music(add, o, events, gain=1.0):
    prog = [[60, 64, 67, 72, 76], [55, 59, 62, 67, 71], [57, 60, 64, 69, 72], [53, 57, 60, 65, 69]]
    order = [0, 2, 1, 3, 4, 2, 3, 1]
    nb = 0; last = -1
    for et, kind, d in events:
        if kind == 'bounce' and et - last > 0.07:
            ch = prog[(nb // 8) % 4]; note = ch[order[nb % 8]] + 12
            add(tone(mid(note), 0.32, 0.17 * gain, 9), o(et)); nb += 1; last = et


POP = None


def pop_sfx():
    p = noise(0.18, 0.5, 30, 0.35, 1)
    return p + tone(220, 0.18, 0.35, 25, (1, 0.5)) * np.linspace(1, 0.2, len(p)).astype(np.float32)


# ═════════════════════════ 1. CONTINENT WAR ═════════════════════════
TEAMS = {
    'AFRICA':   dict(col=(255, 175, 30), pool=['ma', 'ng', 'eg', 'gh', 'za', 'ke', 'dz']),
    'EUROPE':   dict(col=(70, 130, 255), pool=['de', 'fr', 'es', 'it', 'gb', 'pt', 'nl', 'pl']),
    'ASIA':     dict(col=(255, 65, 95), pool=['jp', 'in', 'kr', 'id', 'cn', 'ph', 'vn', 'th']),
    'AMERICAS': dict(col=(40, 215, 120), pool=['us', 'br', 'mx', 'ar', 'ca', 'co', 'cl', 'pe']),
}
PANEL = ['EUROPE', 'ASIA', 'AFRICA', 'AMERICAS']          # panel order TL, TR, BL, BR
EP_ROLES = {1: ('AFRICA', 'EUROPE', 'ASIA', 'AMERICAS'), 2: ('ASIA', 'AMERICAS', 'EUROPE', 'AFRICA'),
            3: ('AMERICAS', 'AFRICA', 'EUROPE', 'ASIA'), 4: ('EUROPE', 'ASIA', 'AMERICAS', 'AFRICA')}
# winner / runner-up / third / first out -> finishing places (16 balls)
ROLE_PLACES = [(1, 16, 13, 10), (2, 3, 5, 8), (4, 6, 7, 9), (11, 12, 14, 15)]
C_OPTS = dict(n=(16, 16), n_hole=(16, 16), r_fn=lambda k: 35.0, T=(13.0, 14.6), duel_hold=1.6)


def continent_direct(seed0, tries, mode='ring'):
    best = None
    for k in range(tries):
        seed = seed0 + k * 1013
        try:
            sim = finalize(gen.make_sim(mode, seed, C_OPTS, (13.0, 17.5)))
        except RuntimeError:
            continue
        place = finish_order(sim); by = {p: i for i, p in place.items()}
        dur = len(sim.frames) * DT
        hero = by[1]
        tl = sim.dead_t[by[10]]; tx = sim.dead_t[by[4]]; ty = sim.dead_t[by[11]]
        nm = near_misses(sim, hero)
        late = sum(1 for t_, m_ in nm if t_ > tl)
        duel = dur - tx
        score = 3 * late + len(nm) - 0.35 * abs(dur - 14.8) + min(duel, 3.0)
        score -= 4 * max(0, tl / dur - 0.62) * 10 + 4 * max(0, 0.28 - tl / dur) * 10
        score -= 3 * max(0, ty / dur - 0.45) * 10
        if best is None or score > best[0]:
            best = (score, seed, sim, nm)
    return best


class ContinentShow(Base):
    theme = 'continent'
    slow_len, fz_len, end_len = 1.0, 0.65, 3.3

    def __init__(s, sim, ep, roles, picks, nm):
        place = finish_order(sim); by = {p: i for i, p in place.items()}
        s.team_of, codes = {}, [None] * sim.n
        rng = random.Random(ep['seed'])
        for role, team in enumerate(roles):
            places = list(ROLE_PLACES[role]); pc = list(picks[team])
            if role == 0:
                codes[by[places[0]]] = pc[0]; rest_p, rest_c = places[1:], pc[1:]
            else:
                rest_p, rest_c = places, pc
            rng.shuffle(rest_c)
            for p, cc in zip(rest_p, rest_c): codes[by[p]] = cc
            for p in places: s.team_of[by[p]] = team
        sim.codes = codes; sim.names = [NAMES.get(cc, cc.upper()) for cc in codes]
        s.roles, s.picks = roles, picks
        s.hero = by[1]; s.wteam = roles[0]
        s.t_lasthope = sim.dead_t[by[10]]
        s.nm = [x for x in nm if x[0] > s.t_lasthope]
        s.members = {tm: [i for i in range(sim.n) if s.team_of[i] == tm] for tm in TEAMS}
        s.out_order = []          # teams in elimination order
        s.wipe_t = {}
        super().__init__(sim, ep)
        s.lasthope_shown = None

    def focus(s, st):
        return np.array([CX, CY])

    def team_alive(s, st, tm):
        return sum(1 for i in s.members[tm] if st['alive'][i])

    def on_event(s, et, kind, d, t):
        sim = s.sim
        if kind == 'out':
            i = d['who']; tm = s.team_of[i]; col = TEAMS[tm]['col']
            s.burst(d['x'], d['y'], col, 30); s.count_pulse = t; s.shake = max(s.shake, 7)
            left_in_team = sum(1 for j in s.members[tm] if sim.dead_t[j] < 0 or sim.dead_t[j] > et + 1e-9)
            if left_in_team == 0:
                s.out_order.append(tm); s.wipe_t[tm] = t
                if len(s.out_order) < 3:          # the last wipe is the win -> freeze card instead
                    s.banner = (t, f"{tm} ELIMINATED!", col); s.shake = 16
                s.toasts.append((t, [sim.codes[i]], f"{sim.names[i].upper()} IS OUT", col))
            else:
                s.toasts.append((t, [sim.codes[i]], f"{sim.names[i].upper()} IS OUT", col))
            if tm == s.wteam and left_in_team == 1:
                s.lasthope_shown = t
                s.toasts.append((t + 1.0, [sim.codes[s.hero]], f"{sim.names[s.hero].upper()} IS {tm}'S LAST HOPE", (150, 105, 0)))
        elif kind == 'twist':
            s.banner = (t, d['text'], (255, 40, 90))

    def process(s, ts, t):
        super().process(ts, t)
        while s.nm and s.nm[0][0] <= ts:
            s.nm.pop(0); s.popups.append((t, ['SO CLOSE!', 'WHOA!', 'CLOSE ONE!'][len(s.popups) % 3]))

    def draw_balls(s, c, st, ts, t, dts):
        sim = s.sim; r = sim.r
        pos, alive = st['pos'], st['alive']
        lh = ts >= s.t_lasthope
        order = [i for i in range(sim.n) if i != s.hero] + [s.hero]
        for i in order:
            tr = s.trails[i]; col = TEAMS[s.team_of[i]]['col']
            if alive[i]:
                if not tr or (tr[-1][0] - pos[i][0]) ** 2 + (tr[-1][1] - pos[i][1]) ** 2 > 4:
                    tr.append((pos[i][0], pos[i][1]))
                if len(tr) > 9: tr.pop(0)
                if len(tr) > 1:
                    pp = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)
                    for k in range(1, len(tr)):
                        u = k / len(tr)
                        pp.setColor(C(col, int(95 * u))); pp.setStrokeWidth(r * 1.4 * u)
                        c.drawLine(tr[k - 1][0], tr[k - 1][1], tr[k][0], tr[k][1], pp)
                if i == s.hero and lh:
                    pulse = 1 + 0.07 * math.sin(ts * 10)
                    c.drawCircle(pos[i][0], pos[i][1], (r + 10) * pulse, skia.Paint(Color=C(GOLD, 160), Style=skia.Paint.kStroke_Style,
                                 StrokeWidth=16, AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 9)))
                img = s.art.flag(sim.codes[i], r)
                c.drawImage(img, pos[i][0] - img.width() / 2, pos[i][1] - img.height() / 2, SAMP)
                c.drawCircle(pos[i][0], pos[i][1], r + 3.5, skia.Paint(Color=C(GOLD if (i == s.hero and lh) else col), Style=skia.Paint.kStroke_Style, StrokeWidth=7, AntiAlias=True))
            elif sim.dead_t[i] >= 0 and s.dep - sim.dead_t[i] < 0.55 and tr:
                u = (s.dep - sim.dead_t[i]) / 0.55
                v = sim.exit_v[i]; x = tr[-1][0] + v[0] * (s.dep - sim.dead_t[i]); y = tr[-1][1] + v[1] * (s.dep - sim.dead_t[i])
                if sim.mode == 'spikes': x, y = tr[-1]
                rr = r * (1 - 0.3 * u)
                if rr > 2:
                    img = s.art.flag(sim.codes[i], r)
                    c.save(); c.translate(x, y); c.scale(rr / r, rr / r)
                    c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=max(0, 1 - u))); c.restore()

    def draw_labels(s, c, st, t):
        if s.phase != 'sim' and s.phase != 'freeze': return
        i = s.hero
        if not st['alive'][i] or st['t'] < s.t_lasthope: return
        S = s.cam[0]; x, y = s.w2s(*st['pos'][i]); rs = s.sim.r * S
        msg = f"{s.wteam}'S LAST HOPE"
        ty = y - rs - 16
        below = ty - 70 < 600
        label(c, x, y + rs + 16 if below else ty, msg, GOLD, fit(msg, 34, 420), below=below)

    def draw_popups(s, c, st, t):
        i = s.hero
        if not st['alive'][i]: return
        S = s.cam[0]; x, y = s.w2s(*st['pos'][i]); rs = s.sim.r * S
        for t0, msg in s.popups:
            age = t - t0
            if age < 0 or age > 0.95: continue
            a = 1 if age < 0.7 else 1 - (age - 0.7) / 0.25
            sc = ease_back(min(1, age / 0.18))
            c.drawCircle(x, y, rs * (1.25 + 1.3 * age), skia.Paint(Color=C(RED, int(220 * (1 - age / 0.95))), Style=skia.Paint.kStroke_Style, StrokeWidth=6, AntiAlias=True))
            ty = y - rs - 110 - 40 * age
            if y - rs - 110 < 660: ty = y + rs + 130 + 40 * age
            c.save(); c.translate(x, ty); c.rotate(-5); c.scale(sc, sc)
            text(c, msg, 0, 0, 62, skia.Color(255, 230, 40, int(255 * a)), tf=TF_B, stroke=11, shadow=False)
            c.restore()

    def team_cell(s, c, cx, cy, tm, st, t):
        col = TEAMS[tm]['col']; mem = s.members[tm]
        n_alive = sum(1 for i in mem if st['alive'][i])
        wiped = n_alive == 0
        w, h = 418, 60
        pulse = 0
        if tm in s.wipe_t: pulse = max(0, 1 - (t - s.wipe_t[tm]) / 0.4)
        bg = (55, 55, 66) if wiped else col
        c.save(); c.translate(cx, cy); c.scale(1 + 0.12 * pulse, 1 + 0.12 * pulse)
        c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(-w / 2, -h / 2, w / 2, h / 2), h / 2, h / 2), skia.Paint(Color=C(bg, 225 if not wiped else 200), AntiAlias=True))
        if tm == s.wteam and n_alive == 1 and not wiped:
            c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(-w / 2, -h / 2, w / 2, h / 2), h / 2, h / 2),
                        skia.Paint(Color=C(GOLD), Style=skia.Paint.kStroke_Style, StrokeWidth=5, AntiAlias=True))
        nm = tm
        tw = text(c, nm, -w / 2 + 24, 10, 28, skia.Color(255, 255, 255, 255 if not wiped else 150), tf=TF_X, align='l', shadow=False, stroke=5)
        if wiped:
            c.drawLine(-w / 2 + 18, 0, -w / 2 + 30 + tw, 0, skia.Paint(Color=C(RED), StrokeWidth=5, AntiAlias=True))
        # mini flags (alive bright, out dim + red x)
        order = sorted(mem, key=lambda i: (not st['alive'][i], i))
        for k, i in enumerate(order):
            x = w / 2 - 30 - k * 38; img = s.art.flag(s.sim.codes[i], 15)
            al = st['alive'][i]
            c.drawImage(img, x - img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=1.0 if al else 0.28))
            if not al:
                p = skia.Paint(Color=C(RED, 230), StrokeWidth=4, AntiAlias=True, StrokeCap=skia.Paint.kRound_Cap)
                c.drawLine(x - 9, -9, x + 9, 9, p); c.drawLine(x - 9, 9, x + 9, -9, p)
        c.restore()

    def draw_hud(s, c, st, t):
        sim = s.sim
        s.draw_title(c, 'CONTINENT WAR', 'LAST CONTINENT STANDING')
        for k, tm in enumerate(PANEL):
            s.team_cell(c, 296 + (k % 2) * 440, 352 + (k // 2) * 72, tm, st, t)
        fresh = s.draw_toast(c, t, 540)
        teams_left = [tm for tm in TEAMS if s.team_alive(st, tm) > 0]
        if len(teams_left) == 2 and not fresh and s.phase == 'sim':
            a_, b_ = sorted(teams_left, key=lambda tm: tm != s.wteam)
            na, nb = s.team_alive(st, a_), s.team_alive(st, b_)
            msg = f"{a_} {na} VS {nb} {b_}"
            sc2 = 1 + 0.05 * math.sin(t * 14)
            c.save(); c.translate(W / 2, 540); c.scale(sc2, sc2); c.translate(-W / 2, -540)
            pill_text(c, s.art, W / 2, 540, msg, (255, 40, 90), 40)
            c.restore()
        s.draw_banner(c, t)

    def draw_freeze(s, c, tt):
        col = TEAMS[s.wteam]['col']
        if not getattr(s, '_won', False):
            s._won = True
            hx, hy = s.sim.frames[-1]['pos'][s.hero]
            for cc in (col, GOLD, WHITE): s.burst(hx, hy, cc, 26, 900)
        s.freeze_text(c, tt, f"{s.wteam} WINS!", col, sub=f"{s.sim.names[s.hero].upper()} DID IT ALONE", glow=GOLD)

    def draw_end(s, c, tt):
        sim = s.sim; col = TEAMS[s.wteam]['col']
        a = s.end_bg(c, tt)
        rays(c, ECX, 600, tt, a, cols=(col, GOLD), n=16)
        medal(c, s.art, sim.codes[s.hero], ECX, 600, 104, ease_back(min(1, tt / 0.3)))
        s.confetti(c, [col, GOLD, WHITE, CYAN], 150, 2, tt)
        hs = ease_back(min(1, max(0, tt - 0.08) / 0.3))
        text(c, f"{s.wteam} WINS!", ECX, 806, fit(f"{s.wteam} WINS!", 96, 840), C(col), stroke=12, scale=hs)
        if tt > 0.22:
            u = ease_back(min(1, (tt - 0.22) / 0.25)); m = f"{sim.names[s.hero].upper()} CARRIED THE TEAM"
            text(c, m, ECX, 870, fit(m, 46, 820), skia.ColorWHITE, tf=TF_B, stroke=9, scale=u)
        ranking = [s.wteam] + list(reversed(s.out_order))
        for tm in TEAMS:
            if tm not in ranking: ranking.append(tm)
        for k, tm in enumerate(ranking[:4]):
            t0 = 0.4 + k * 0.12
            u = ease_back(min(1, max(0, (tt - t0) / 0.22)))
            if u <= 0: continue
            y = 948 + k * 62; tc = TEAMS[tm]['col']
            c.save(); c.translate(ECX, y); c.scale(u, u)
            wdt = 600
            c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(-wdt / 2, -26, wdt / 2, 26), 26, 26), skia.Paint(Color=C(tc, 230 if k == 0 else 150), AntiAlias=True))
            text(c, f"#{k + 1}", -wdt / 2 + 22, 12, 32, C(GOLD) if k == 0 else skia.ColorWHITE, tf=TF_B, align='l', shadow=False, stroke=5)
            text(c, tm, -wdt / 2 + 92, 11, 30, skia.ColorWHITE, tf=TF_X, align='l', shadow=False, stroke=5)
            for j, i in enumerate(s.members[tm]):
                img = s.art.flag(sim.codes[i], 16)
                c.drawImage(img, wdt / 2 - 34 - j * 40 - img.width() / 2, -img.height() / 2, SAMP)
            c.restore()
        s.cta(c, tt, 'COMMENT YOUR CONTINENT', f"SUBSCRIBE FOR EP {s.ep['ep'] + 1}", 1.0)
        s.draw_title(c, 'CONTINENT WAR', 'LAST CONTINENT STANDING')

    def sfx(s, add, o):
        sim = s.sim
        bounce_music(add, o, sim.events)
        pop = pop_sfx(); hit = tone(1200, 0.05, 0.08, 70, (1,))
        seen = {tm: 0 for tm in TEAMS}
        for et, kind, d in sim.events:
            to = o(et)
            if kind == 'hit': add(hit, to)
            elif kind == 'out':
                add(pop, to)
                tm = s.team_of[d['who']]; seen[tm] += 1
                if seen[tm] == 4:   # team wiped: low hit + crowd 'ohh'
                    add(tone(mid(41), 0.8, 0.45, 4, (1, 0.6, 0.3)), to)
                    n = int(SR * 0.9); tt = np.arange(n) / SR
                    add((noise(0.9, 0.5, 0, 0.15, 61)[:n] * np.sin(np.pi * tt / 0.9) * 0.35).astype(np.float32), to)
                if tm == s.wteam and seen[tm] == 3:   # last hope sting
                    for nn in (45, 52, 57):
                        add(tone(mid(nn), 1.2, 0.12, 2.5, (1, 0.5, 0.25)), to + 0.95)
                if d['left'] <= 3: add(tone(mid(48), 0.4, 0.35, 8, (1, 0.6)), to)
            elif kind == 'twist':
                sw = np.arange(int(SR * 0.5)) / SR
                add((np.sin(2 * np.pi * (300 + 900 * sw / 0.5) * sw) * 0.18 * (1 - sw / 0.5)).astype(np.float32), to)
        for nt, m in near_misses(sim, s.hero):
            if nt < s.t_lasthope: continue
            to = o(nt)
            wn = noise(0.45, 0.35, 0.0, 0.25, 11); e = np.sin(np.linspace(0, np.pi, len(wn))) ** 2
            add((wn * e).astype(np.float32), to - 0.25)


def run_continent(a):
    ep_n = a.ep
    roles = EP_ROLES.get(ep_n, EP_ROLES[1 + (ep_n - 1) % 4])
    rng = random.Random(1000 + ep_n)
    picks = {}
    for tm, info in TEAMS.items():
        pool = list(info['pool'])
        picks[tm] = pool[:4] if ep_n == 1 else rng.sample(pool, 4)
    mode = ['ring', 'spikes', 'hole'][(ep_n - 1) % 3]
    seed0 = a.seed if a.seed is not None else 4242 + ep_n * 7919
    score, seed, sim, nm = continent_direct(seed0, a.tries, mode)
    ep = dict(ep=ep_n, seed=seed)
    rd = ContinentShow(sim, ep, roles, picks, nm)
    meta = dict(show='continent', ep=ep_n, mode=mode, seed=seed, score=round(score, 2), winner=rd.wteam,
                hero=sim.names[rd.hero], dur=round(rd.ntot / FPS, 2))
    return rd, meta


# ═════════════════════════ 2. EAT OR GET EATEN ═════════════════════════
POP20 = ['us', 'in', 'br', 'id', 'ph', 'mx', 'gb', 'de', 'fr', 'jp', 'tr', 'eg', 'ng', 'pk', 'vn', 'th', 'kr', 'es', 'it', 'ar']


class AbsorbSim:
    mode = 'absorb'

    def __init__(s, seed, n=20):
        s.rng = rng = random.Random(seed)
        s.n = n
        s.codes = list(POP20[:n]); s.names = [NAMES[c] for c in s.codes]
        s.rad = np.array([rng.uniform(27.0, 35.0) for _ in range(n)])
        s.rad0 = s.rad.copy()
        s.R = R0; s.t = 0.0; s.events, s.frames = [], []
        s.alive = np.ones(n, bool); s.dead_t = np.full(n, -1.0); s.eaten_by = np.full(n, -1); s.eats = np.zeros(n, int)
        s.T = rng.uniform(13.0, 14.5)
        s.rf = math.sqrt((s.rad ** 2).sum())
        s.R_end = max(s.rf * 1.34, 215.0)
        P = np.zeros((n, 2)); placed = []
        for i in np.argsort(-s.rad):
            for _ in range(8000):
                a = rng.uniform(0, 2 * math.pi); d = math.sqrt(rng.random()) * (s.R - s.rad[i] - 12)
                p = (CX + d * math.cos(a), CY + d * math.sin(a))
                if all((p[0] - P[j][0]) ** 2 + (p[1] - P[j][1]) ** 2 > (s.rad[i] + s.rad[j] + 26) ** 2 for j in placed): break
            P[i] = p; placed.append(i)
        s.pos = P
        ang = np.array([rng.uniform(0, 2 * math.pi) for _ in range(n)])
        s.boost = 1.0
        s.vel = np.stack([np.cos(ang), np.sin(ang)], 1) * s.spd(s.rad)[:, None]
        s.twist_done = False; s.winner = None; s.big = int(np.argmax(s.rad)); s.last_bounce = -1.0; s.duel_t = None
        s.p = 0.5; s.k = 1.2; s.last_hit = -1.0
        s.full = np.zeros(n)          # digesting until this time (can't eat)

    def spd(s, r):
        return 470.0 * (31.0 / r) ** 0.6 * s.boost

    def target(s, t):
        u = min(1.0, t / s.T)
        return 1 + (s.n - 1) * (1 - u) ** 1.15

    def ev(s, kind, **d):
        s.events.append((s.t, kind, d))

    def step(s):
        na = int(s.alive.sum())
        err = na - s.target(s.t)
        if not s.twist_done and s.t > s.T * 0.42:
            s.twist_done = True; s.ev('twist', text='ARENA SHRINKING!')
        if s.twist_done:
            rate = 0.22 + 0.12 * max(0.0, err)
            s.R += (s.R_end - s.R) * min(1.0, rate * DT)
        s.boost = min(1.45, 1.0 + 0.08 * max(0.0, err))
        if na == 2 and s.duel_t is None: s.duel_t = s.t
        # pacing director: how much bigger you must be to eat (1.0 = any bigger flag eats)
        want = 0.45 + 0.22 * err
        if na == s.n and s.t > 0.5: want = 0.95                     # hook: first gulp inside ~1s
        if na == 2: want = 0.02 if s.t - s.duel_t < 1.5 else 1.0     # final: bounce first, then gulp
        want = max(0.02, min(1.0, want))
        s.p += (want - s.p) * 0.04
        s.k = 1.0 + 0.5 * (1 - s.p) ** 1.5
        for _ in range(SUB):
            s.substep(DT / SUB)
            if s.winner is not None: break
        s.t += DT

    def eat(s, a, b):
        ra, rb = s.rad[a], s.rad[b]
        wa, wb = ra * ra, rb * rb
        s.pos[a] = s.pos[a] + (s.pos[b] - s.pos[a]) * wb / (wa + wb) * 0.5
        s.rad[a] = math.sqrt(wa + wb)
        s.alive[b] = False; s.dead_t[b] = s.t; s.eaten_by[b] = a; s.eats[a] += 1
        s.full[a] = s.t + 0.25 + 2.2 * (1 - s.p) ** 1.3
        prev = s.big
        al = np.where(s.alive)[0]; s.big = int(al[np.argmax(s.rad[al])])
        s.ev('eat', who=int(a), ate=int(b), x=float(s.pos[b][0]), y=float(s.pos[b][1]), r=float(s.rad[a]), rb=float(rb), ra=float(ra), left=int(len(al)))
        if s.big != prev: s.ev('crown', who=s.big)

    def substep(s, dt):
        al = np.where(s.alive)[0]
        if s.duel_t is not None and s.t - s.duel_t > 1.5 and len(al) == 2:   # final: they find each other
            a, b = al; d = s.pos[b] - s.pos[a]; d = d / (np.linalg.norm(d) + 1e-6)
            for i, sg in ((a, 1.0), (b, -1.0)):
                sp_ = np.linalg.norm(s.vel[i]) + 1e-6; v = s.vel[i] / sp_
                v = v * 0.93 + d * sg * 0.07; s.vel[i] = v / (np.linalg.norm(v) + 1e-6) * sp_
        s.pos[al] += s.vel[al] * dt
        if len(al) > 1:
            P = s.pos[al]; D = P[:, None, :] - P[None, :, :]
            dist = np.sqrt((D ** 2).sum(-1)); rr = s.rad[al][:, None] + s.rad[al][None, :]
            ii, jj = np.where(np.triu(dist < rr, 1))
            for a, b in zip(ii, jj):
                A, B = al[a], al[b]
                if not (s.alive[A] and s.alive[B]): continue
                if s.rad[A] < s.rad[B]: A, B = B, A
                dv = s.pos[A] - s.pos[B]; dd = math.hypot(*dv) + 1e-6
                if s.rad[A] >= s.rad[B] * s.k and s.t >= s.full[A]:
                    if dd < (s.rad[A] + s.rad[B]) * 0.97: s.eat(A, B)
                    continue
                # too close in size -> they bounce off each other (mass ~ area)
                nrm = dv / dd; ov = s.rad[A] + s.rad[B] - dd
                ma, mb = s.rad[A] ** 2, s.rad[B] ** 2
                s.pos[A] += nrm * ov * mb / (ma + mb); s.pos[B] -= nrm * ov * ma / (ma + mb)
                rel = np.dot(s.vel[A] - s.vel[B], nrm)
                if rel < 0:
                    s.vel[A] -= 2 * mb / (ma + mb) * rel * nrm; s.vel[B] += 2 * ma / (ma + mb) * rel * nrm
                    if s.t - s.last_hit > 0.05: s.last_hit = s.t; s.ev('hit', x=float(s.pos[A][0]), a=int(A), b=int(B))
        for i in np.where(s.alive)[0]:
            dx, dy = s.pos[i][0] - CX, s.pos[i][1] - CY; d = math.hypot(dx, dy) + 1e-6
            lim = max(0.0, s.R - 7 - s.rad[i])
            if d > lim:
                nx, ny = dx / d, dy / d
                vn = s.vel[i][0] * nx + s.vel[i][1] * ny
                if vn > 0:
                    s.vel[i] -= 2 * vn * np.array([nx, ny])
                    if s.t - s.last_bounce > 0.075: s.last_bounce = s.t; s.ev('bounce', who=int(i))
                s.pos[i] = [CX + nx * lim, CY + ny * lim]
        al = np.where(s.alive)[0]
        sp = np.linalg.norm(s.vel[al], axis=1, keepdims=True) + 1e-6
        s.vel[al] = s.vel[al] / sp * s.spd(s.rad[al])[:, None]
        if len(al) == 1 and s.winner is None:
            s.winner = int(al[0]); s.ev('win', who=s.winner)

    def run(s):
        while s.winner is None and s.t < 40:
            s.frames.append(dict(pos=s.pos.copy(), alive=s.alive.copy(), rad=s.rad.copy(), R=s.R, t=s.t, big=s.big, full=s.full.copy()))
            s.step()
        s.frames.append(dict(pos=s.pos.copy(), alive=s.alive.copy(), rad=s.rad.copy(), R=s.R, t=s.t, big=s.big, full=s.full.copy()))
        return s.winner is not None


def absorb_direct(seed0, tries):
    best = None
    for k in range(tries):
        seed = seed0 + k * 1013
        sim = AbsorbSim(seed)
        if not sim.run(): continue
        dur = len(sim.frames) * DT
        if not (12.5 <= dur <= 19.5): continue
        eats = [(et, d) for et, kd, d in sim.events if kd == 'eat']
        crowns = sum(1 for et, kd, d in sim.events if kd == 'crown')
        w = sim.winner; last = eats[-1][1]
        ratio = last['rb'] / last['ra']
        rank0 = int((sim.rad0 > sim.rad0[w]).sum()) + 1
        # 3 -> 2: did eating the small one flip who is bigger?
        flip = 0
        for et, d in eats:
            if d['left'] == 2:
                fr = sim.frames[min(len(sim.frames) - 1, int(et / DT))]
                other = [j for j in range(sim.n) if fr['alive'][j] and j not in (d['who'], d['ate'])]
                if other and d['ra'] < fr['rad'][other[0]] < d['r']: flip = 1
        score = 1.4 * min(crowns, 7) + 5 * ratio + (3 if rank0 > sim.n / 2 else 0) + 0.4 * min(sim.eats[w], 9) + 9 * flip - 0.4 * abs(dur - 15.0)
        if best is None or score > best[0]:
            best = (score, seed, sim, dict(crowns=crowns, ratio=round(ratio, 2), rank0=rank0, flip=flip))
    return best


class AbsorbShow(Base):
    theme = 'absorb'
    slow_len, fz_len, end_len = 0.9, 0.6, 3.2
    lerp_arrays = ('rad',)

    def __init__(s, sim, ep, story):
        s.story = story
        super().__init__(sim, ep)
        s.drad = sim.rad0.copy()
        s.w = sim.winner

    def focus(s, st):
        return np.array([CX, CY])

    def on_event(s, et, kind, d, t):
        sim = s.sim
        if kind == 'eat':
            a, b = d['who'], d['ate']
            big = d['rb'] > 48
            s.burst(d['x'], d['y'], (255, 230, 120) if not big else (255, 90, 90), 16 if not big else 34, 380 if not big else 650)
            s.count_pulse = t; s.shake = max(s.shake, 5 + d['rb'] * 0.12)
            msg = f"{sim.names[a].upper()} ATE {sim.names[b].upper()}"
            s.toasts.append((t, [sim.codes[a], sim.codes[b]], msg, (200, 40, 70) if big else None))
            if big: s.popups.append((t, a, 'GULP!'))
        elif kind == 'crown':
            s.crown_t = t
        elif kind == 'twist':
            s.banner = (t, d['text'], (255, 120, 40))

    def draw_arena(s, c, st, ts, t):
        R = st['R']; th = s.th
        shrinking = R < R0 - 2
        col = th['ring2'] if shrinking else th['ring']
        rect = skia.Rect(CX - R, CY - R, CX + R, CY + R)
        c.drawOval(rect, skia.Paint(Color=C(col, 190), Style=skia.Paint.kStroke_Style, StrokeWidth=24, AntiAlias=True,
                                     MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14)))
        c.drawOval(rect, skia.Paint(Color=C(col), Style=skia.Paint.kStroke_Style, StrokeWidth=12, AntiAlias=True))
        if shrinking:   # inward chevrons
            p = skia.Paint(Color=C(col, 150), Style=skia.Paint.kStroke_Style, StrokeWidth=5, AntiAlias=True, StrokeCap=skia.Paint.kRound_Cap)
            for k in range(12):
                a = k * math.pi / 6 + ts * 0.4
                ox, oy = math.cos(a), math.sin(a)
                bx, by = CX + ox * (R + 34), CY + oy * (R + 34)
                tx, ty = -oy, ox
                c.drawLine(bx + tx * 12 + ox * 10, by + ty * 12 + oy * 10, bx - ox * 4, by - oy * 4, p)
                c.drawLine(bx - tx * 12 + ox * 10, by - ty * 12 + oy * 10, bx - ox * 4, by - oy * 4, p)

    def draw_balls(s, c, st, ts, t, dts):
        sim = s.sim; pos, alive, rad = st['pos'], st['alive'], st['rad']
        if dts > 0:
            k = min(1.0, dts * 14)
            s.drad[alive] += (rad[alive] - s.drad[alive]) * k
        # being eaten
        for i in range(sim.n):
            if alive[i] or sim.dead_t[i] < 0: continue
            age = s.dep - sim.dead_t[i]
            if age < 0 or age > 0.3: continue
            e = sim.eaten_by[i]; tr = s.trails[i]
            if not tr: continue
            u = age / 0.3
            x = tr[-1][0] + (pos[e][0] - tr[-1][0]) * smooth(u); y = tr[-1][1] + (pos[e][1] - tr[-1][1]) * smooth(u)
            rr = s.drad[i] * (1 - u) ** 1.5
            if rr > 1.5:
                img = s.art.flag(sim.codes[i], max(8, int(s.drad[i] / 2) * 2))
                sc = rr / (img.width() / 2 - 2)
                c.save(); c.translate(x, y); c.scale(sc, sc)
                c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=max(0.0, 1 - u * 0.6))); c.restore()
        order = sorted([i for i in range(sim.n) if alive[i]], key=lambda i: s.drad[i])
        big = st['big']
        for i in order:
            tr = s.trails[i]; r = s.drad[i]
            if not tr or (tr[-1][0] - pos[i][0]) ** 2 + (tr[-1][1] - pos[i][1]) ** 2 > 4: tr.append((pos[i][0], pos[i][1]))
            if len(tr) > 8: tr.pop(0)
            if len(tr) > 1:
                pp = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)
                tc = GOLD if i == big else WHITE
                for k in range(1, len(tr)):
                    u = k / len(tr); pp.setColor(C(tc, int((90 if i == big else 55) * u))); pp.setStrokeWidth(r * 1.3 * u)
                    c.drawLine(tr[k - 1][0], tr[k - 1][1], tr[k][0], tr[k][1], pp)
            q = max(8, int(r / 2) * 2)
            img = s.art.flag(sim.codes[i], q)
            sc = r / q
            c.save(); c.translate(pos[i][0], pos[i][1]); c.scale(sc, sc)
            c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP); c.restore()
            if i == big:
                c.drawCircle(pos[i][0], pos[i][1], r + 3, skia.Paint(Color=C(GOLD), Style=skia.Paint.kStroke_Style, StrokeWidth=6, AntiAlias=True))
            rem = st['full'][i] - st['t'] if 'full' in st else 0
            if rem > 0.12:   # digesting -> can't eat yet (thin countdown ring)
                rr_ = r + (11 if i == big else 7)
                c.drawArc(skia.Rect(pos[i][0] - rr_, pos[i][1] - rr_, pos[i][0] + rr_, pos[i][1] + rr_), -90, 360 * min(1, rem / 2.45), False,
                          skia.Paint(Color=skia.Color(255, 255, 255, 170), Style=skia.Paint.kStroke_Style, StrokeWidth=4, AntiAlias=True, StrokeCap=skia.Paint.kRound_Cap))
        # crown on the biggest flag
        if alive[big] and s.phase != 'end':
            r = s.drad[big]; bob = math.sin(ts * 7) * 3
            ct = getattr(s, 'crown_t', -9); jump = max(0, 1 - (t - ct) / 0.35)
            crown(c, pos[big][0], pos[big][1] - r - 2 + bob - 26 * jump, max(0.17, r * 0.0072) * (1 + 0.4 * jump))

    def draw_labels(s, c, st, t):
        sim = s.sim; S = s.cam[0]
        for i in range(sim.n):
            if not st['alive'][i]: continue
            r = s.drad[i]
            if r < 46: continue
            x, y = s.w2s(*st['pos'][i]); rs = r * S
            size = max(24, min(46, r * 0.42))
            text(c, sim.names[i].upper(), x, y + rs + size + 4, size, skia.ColorWHITE, tf=TF_B, stroke=8, shadow=False)

    def draw_popups(s, c, st, t):
        if s.phase != 'sim': return
        S = s.cam[0]
        for t0, i, msg in s.popups:
            age = t - t0
            if age < 0 or age > 0.8 or not st['alive'][i]: continue
            x, y = s.w2s(*st['pos'][i]); rs = s.drad[i] * S
            a = 1 if age < 0.6 else 1 - (age - 0.6) / 0.2
            sc = ease_back(min(1, age / 0.16))
            ty = y - rs - 70 - 30 * age
            if ty < 660: ty = y + rs + 110
            c.save(); c.translate(x, ty); c.rotate(-6); c.scale(sc, sc)
            text(c, msg, 0, 0, 70, skia.Color(255, 230, 40, int(255 * a)), tf=TF_B, stroke=12, shadow=False)
            c.restore()

    def draw_hud(s, c, st, t):
        sim = s.sim
        s.draw_title(c, 'EAT OR GET EATEN', 'BIGGER FLAG EATS SMALLER')
        big = st['big']
        lab = f"BIGGEST: {sim.names[big].upper()}"
        chip(c, s.art, W / 2, 342, lab, (150, 105, 0), 29, sim.codes[big])
        n = int(st['alive'].sum())
        s.draw_counter(c, n, t)
        fresh = s.draw_toast(c, t, 540)
        if not fresh and s.phase == 'sim':
            al = sorted([i for i in range(sim.n) if st['alive'][i]], key=lambda i: -st['rad'][i])
            msg = None
            if n == 3:
                a_, b_, c_ = al
                if st['rad'][b_] ** 2 + st['rad'][c_] ** 2 > st['rad'][a_] ** 2:
                    msg = f"WHOEVER EATS {sim.names[c_].upper()} WINS!"
            elif n == 2:
                msg = f"{sim.names[al[0]].upper()} VS {sim.names[al[1]].upper()}"
            if msg:
                sc2 = 1 + 0.05 * math.sin(t * 14)
                c.save(); c.translate(W / 2, 540); c.scale(sc2, sc2); c.translate(-W / 2, -540)
                pill_text(c, s.art, W / 2, 540, msg, (255, 40, 90), 40)
                c.restore()
        s.draw_banner(c, t)

    def draw_freeze(s, c, tt):
        if not getattr(s, '_won', False):
            s._won = True
            hx, hy = s.sim.frames[-1]['pos'][s.w]
            for cc in (GOLD, WHITE, (80, 255, 190)): s.burst(hx, hy, cc, 26, 900)
        s.freeze_text(c, tt, 'GULP!', GOLD, sub=f"{s.sim.names[s.w].upper()} ATE THEM ALL", glow=(255, 120, 40))

    def draw_end(s, c, tt):
        sim = s.sim; w = s.w
        a = s.end_bg(c, tt)
        rays(c, ECX, 600, tt, a, cols=(GOLD, (80, 255, 190)), n=16)
        medal(c, s.art, sim.codes[w], ECX, 600, 112, ease_back(min(1, tt / 0.3)))
        s.confetti(c, [GOLD, WHITE, (80, 255, 190), (255, 120, 40)], 150, 2, tt)
        hs = ease_back(min(1, max(0, tt - 0.08) / 0.3))
        m = f"{sim.names[w].upper()} WINS!"
        text(c, m, ECX, 818, fit(m, 96, 840), C(GOLD), stroke=12, scale=hs)
        if tt > 0.22:
            u = ease_back(min(1, (tt - 0.22) / 0.25))
            m2 = f"ATE {sim.eats[w]} FLAGS BY ITSELF"
            text(c, m2, ECX, 884, fit(m2, 48, 820), skia.ColorWHITE, tf=TF_B, stroke=9, scale=u)
        if tt > 0.38:
            u = ease_back(min(1, (tt - 0.38) / 0.25)); r0 = s.story['rank0']
            if r0 >= sim.n - 4: m3 = 'STARTED AS ONE OF THE SMALLEST'
            elif r0 >= 8: m3 = f"STARTED AS #{r0} OF {sim.n} IN SIZE"
            else: m3 = f"THE CROWN CHANGED HANDS {s.story['crowns']} TIMES"
            text(c, m3, ECX, 944, fit(m3, 38, 800), C(CYAN), tf=TF_X, stroke=7, scale=u)
        eaten = [i for i in range(sim.n) if sim.eaten_by[i] == w]
        eaten.sort(key=lambda i: sim.dead_t[i])
        if eaten and tt > 0.5:
            nshow = len(eaten); sp = min(78, 760 / max(1, nshow)); rr = min(30, sp * 0.42)
            x0 = ECX - sp * (nshow - 1) / 2
            for k, i in enumerate(eaten):
                u = ease_back(min(1, max(0, (tt - 0.5 - k * 0.06) / 0.18)))
                if u <= 0: continue
                img = s.art.flag(sim.codes[i], int(rr))
                c.save(); c.translate(x0 + k * sp, 1036); c.scale(u, u)
                c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=0.85)); c.restore()
            text(c, 'ON THE MENU', ECX, 1100, 26, skia.Color(190, 195, 210), tf=TF_X, shadow=False)
        s.cta(c, tt, 'COMMENT YOUR COUNTRY', f"SUBSCRIBE FOR EP {s.ep['ep'] + 1}", 1.1)
        s.draw_title(c, 'EAT OR GET EATEN', 'BIGGER FLAG EATS SMALLER')

    def sfx(s, add, o):
        sim = s.sim
        bounce_music(add, o, sim.events, 0.8)
        for et, kind, d in sim.events:
            to = o(et)
            if kind == 'eat':
                rb = d['rb']; f0 = 560 * (30.0 / rb) ** 0.7
                n = int(SR * 0.16); tt = np.arange(n) / SR
                f = f0 * (1 - 0.45 * tt / 0.16)
                g = (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 14) * 0.32).astype(np.float32)
                add(g, to); add(noise(0.08, 0.22, 40, 0.4, 7), to)
                if rb > 45: add(tone(mid(38), 0.6, 0.5, 6, (1, 0.5)), to)
                if d['left'] <= 3: add(tone(mid(48), 0.4, 0.35, 8, (1, 0.6)), to)
            elif kind == 'crown':
                add(tone(1568, 0.35, 0.10, 9), to); add(tone(2349, 0.4, 0.08, 8), to + 0.06)
            elif kind == 'twist':
                n = int(SR * 0.7); tt = np.arange(n) / SR
                add((np.sin(2 * np.pi * (900 * tt - 500 * tt ** 2)) * 0.16 * (1 - tt / 0.7)).astype(np.float32), to)


def run_absorb(a):
    seed0 = a.seed if a.seed is not None else 777 + a.ep * 7919
    score, seed, sim, story = absorb_direct(seed0, a.tries)
    rng = random.Random(seed)
    codes = list(POP20); rng.shuffle(codes)
    sim.codes = codes[:sim.n]; sim.names = [NAMES[c] for c in sim.codes]
    rd = AbsorbShow(sim, dict(ep=a.ep, seed=seed), story)
    meta = dict(show='absorb', ep=a.ep, seed=seed, score=round(score, 2), winner=sim.names[sim.winner], dur=round(rd.ntot / FPS, 2), **story)
    return rd, meta


# ═════════════════════════ 3. RIVALRY DUEL ═════════════════════════
RIVALRIES = {1: (('pt', 'Portugal', (215, 30, 45)), ('es', 'Spain', (255, 196, 0))),
             2: (('gb-eng', 'England', (235, 235, 245)), ('fr', 'France', (40, 90, 230))),
             3: (('us', 'USA', (60, 110, 230)), ('mx', 'Mexico', (0, 150, 70))),
             4: (('de', 'Germany', (255, 205, 0)), ('nl', 'Netherlands', (255, 120, 0)))}


def seg_dist(p, a, b):
    ab = b - a; u = max(0.0, min(1.0, float(np.dot(p - a, ab) / (np.dot(ab, ab) + 1e-9))))
    q = a + ab * u
    return math.hypot(*(p - q)), q


def seg_cross(p1, p2, p3, p4):
    d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
    if abs(d) < 1e-9: return None
    u = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
    v = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d
    if 0 <= u <= 1 and 0 <= v <= 1: return p1 + (p2 - p1) * u
    return None


class DuelSim:
    mode = 'duel'

    def __init__(s, seed):
        s.rng = rng = random.Random(seed)
        s.n = 2; s.r = 62.0; s.R = R0
        s.codes, s.names = ['pt', 'es'], ['Portugal', 'Spain']
        s.pos = np.array([[CX - 150, CY + rng.uniform(-70, 70)], [CX + 150, CY + rng.uniform(-70, 70)]], float)
        a = [rng.uniform(0, 2 * math.pi) for _ in range(2)]
        s.base = 465.0; s.boost = 1.0
        s.vel = np.array([[math.cos(x), math.sin(x)] for x in a]) * s.base
        s.ang = np.array([rng.uniform(0, 2 * math.pi) for _ in range(2)])
        w = rng.uniform(4.1, 4.7); sg = rng.choice([1, -1])
        s.om = np.array([w * sg, -w * sg * rng.uniform(0.92, 1.08)])
        s.blen = np.array([84.0, 84.0]); s.dmg = np.array([8.0, 8.0]); s.hp = np.array([100.0, 100.0])
        s.cool = np.array([-9.0, -9.0]); s.last_clash = -9.0; s.hits = [0, 0]; s.clashes = 0
        s.t = 0.0; s.events, s.frames = [], []
        s.alive = np.ones(2, bool); s.dead_t = np.full(2, -1.0); s.winner = None
        s.twist_done = False; s.last_bounce = -1.0; s.last_bump = -1.0

    def ev(s, kind, **d):
        s.events.append((s.t, kind, d))

    def blade(s, i):
        u = np.array([math.cos(s.ang[i]), math.sin(s.ang[i])])
        return s.pos[i] + u * (s.r - 6), s.pos[i] + u * (s.r + s.blen[i])

    def step(s):
        if not s.twist_done and s.t > 6.5:
            s.twist_done = True; s.boost = 1.18; s.om *= 1.2; s.ev('twist', text='SPEED UP!')
        for _ in range(SUB):
            s.substep(DT / SUB)
            if s.winner is not None: break
        s.t += DT

    def substep(s, dt):
        r = s.r
        for i in (0, 1):   # duelists drift toward each other
            d = s.pos[1 - i] - s.pos[i]; d = d / (np.linalg.norm(d) + 1e-6)
            sp_ = np.linalg.norm(s.vel[i]) + 1e-6; v = s.vel[i] / sp_ * 0.98 + d * 0.02
            s.vel[i] = v / (np.linalg.norm(v) + 1e-6) * sp_
        s.pos += s.vel * dt
        s.ang += s.om * dt * s.boost
        # body vs body
        dv = s.pos[0] - s.pos[1]; dd = math.hypot(*dv) + 1e-6
        if dd < 2 * r:
            nrm = dv / dd; ov = 2 * r - dd
            s.pos[0] += nrm * ov / 2; s.pos[1] -= nrm * ov / 2
            rel = np.dot(s.vel[0] - s.vel[1], nrm)
            if rel < 0:
                s.vel[0] -= rel * nrm; s.vel[1] += rel * nrm
                if s.t - s.last_bump > 0.1: s.last_bump = s.t; s.ev('bump', x=float((s.pos[0][0] + s.pos[1][0]) / 2))
        # blade vs blade
        a0, a1 = s.blade(0); b0, b1 = s.blade(1)
        xp = seg_cross(a0, a1, b0, b1)
        clashed = False
        if xp is not None and s.t - s.last_clash > 0.3:
            s.last_clash = s.t; s.clashes += 1; clashed = True
            s.om *= -1
            n01 = (s.pos[1] - s.pos[0]); n01 = n01 / (np.linalg.norm(n01) + 1e-6)
            s.vel[0] -= n01 * 200; s.vel[1] += n01 * 200
            s.cool[:] = np.maximum(s.cool, s.t - 0.25)
            s.ev('clash', x=float(xp[0]), y=float(xp[1]))
        # blade vs body
        if not clashed:
            for att in (0, 1):
                vic = 1 - att
                if s.t - s.cool[att] < 0.42: continue
                p0, p1 = s.blade(att)
                d, q = seg_dist(s.pos[vic], p0, p1)
                if d < r - 2:
                    dmg = float(s.dmg[att])
                    s.hp[vic] = max(0.0, s.hp[vic] - dmg); s.cool[att] = s.t; s.hits[att] += 1
                    nav = s.pos[vic] - s.pos[att]; nav = nav / (np.linalg.norm(nav) + 1e-6)
                    s.vel[vic] += nav * 430; s.vel[att] -= nav * 110
                    s.blen[att] = min(150.0, s.blen[att] + 7); s.dmg[att] += 1
                    s.ev('hit', att=att, vic=vic, dmg=dmg, x=float(q[0]), y=float(q[1]), hp=float(s.hp[vic]))
                    if s.hp[vic] <= 0:
                        s.alive[vic] = False; s.dead_t[vic] = s.t; s.winner = att
                        s.ev('ko', who=att, vic=vic)
                        return
        # walls
        for i in (0, 1):
            dx, dy = s.pos[i][0] - CX, s.pos[i][1] - CY; d = math.hypot(dx, dy) + 1e-6
            lim = s.R - 8 - r
            if d > lim:
                nx, ny = dx / d, dy / d
                vn = s.vel[i][0] * nx + s.vel[i][1] * ny
                if vn > 0:
                    s.vel[i] -= 2 * vn * np.array([nx, ny])
                    if s.t - s.last_bounce > 0.09: s.last_bounce = s.t; s.ev('bounce', who=i)
                s.pos[i] = [CX + nx * lim, CY + ny * lim]
        # speed relaxes back to base (knockbacks fade)
        for i in (0, 1):
            sp = np.linalg.norm(s.vel[i]) + 1e-6; tgt = s.base * s.boost
            new = tgt + (sp - tgt) * math.exp(-2.5 * dt)
            s.vel[i] *= max(new, tgt * 0.6) / sp

    def snap(s):
        return dict(pos=s.pos.copy(), alive=s.alive.copy(), ang=s.ang.copy(), blen=s.blen.copy(), hp=s.hp.copy(), R=s.R, t=s.t,
                    dmg=s.dmg.copy())

    def run(s):
        while s.winner is None and s.t < 40:
            s.frames.append(s.snap()); s.step()
        s.frames.append(s.snap())
        return s.winner is not None


def duel_direct(seed0, tries):
    best = None
    for k in range(tries):
        seed = seed0 + k * 1013
        sim = DuelSim(seed)
        if not sim.run(): continue
        dur = len(sim.frames) * DT
        if not (13.0 <= dur <= 19.0): continue
        hp = [100.0, 100.0]; lead = 0; changes = 0; maxdef = [0.0, 0.0]; comebacks = 0
        for et, kd, d in sim.events:
            if kd != 'hit': continue
            hp[d['vic']] = d['hp']
            l = (hp[0] > hp[1]) - (hp[0] < hp[1])
            if l and l != lead:
                if lead: changes += 1
                lead = l
        w = sim.winner; whp = sim.hp[w]
        # winner was behind by a lot at some point = comeback
        hp = [100.0, 100.0]; worst = 0.0
        for et, kd, d in sim.events:
            if kd == 'hit':
                hp[d['vic']] = d['hp']; worst = max(worst, hp[1 - w] - hp[w])
        score = 3 * min(changes, 4) + (5 if whp <= 20 else 2 if whp <= 35 else 0) + (3 if whp <= 10 else 0) \
            + 0.8 * min(sim.clashes, 4) + (4 if worst >= 20 else 0) - 0.3 * abs(dur - 16.0)
        if best is None or score > best[0]:
            best = (score, seed, sim, dict(changes=changes, whp=round(whp), clashes=sim.clashes, worst=round(worst)))
    return best


def draw_blade(c, x, y, ang, r, blen, col, alpha=1.0):
    c.save(); c.translate(x, y); c.rotate(math.degrees(ang))
    b0 = r - 4; tip = r + blen
    path = skia.Path(); path.moveTo(b0 + 8, -10); path.lineTo(tip - 26, -8); path.lineTo(tip, 0); path.lineTo(tip - 26, 8); path.lineTo(b0 + 8, 10); path.close()
    sh = skia.GradientShader.MakeLinear([skia.Point(0, -10), skia.Point(0, 10)],
                                        [skia.Color(250, 252, 255, int(255 * alpha)), skia.Color(170, 180, 196, int(255 * alpha)), skia.Color(110, 118, 135, int(255 * alpha))], [0, 0.5, 1])
    c.drawPath(path, skia.Paint(Shader=sh, AntiAlias=True))
    c.drawPath(path, skia.Paint(Color=skia.Color(20, 20, 30, int(200 * alpha)), Style=skia.Paint.kStroke_Style, StrokeWidth=2.5, AntiAlias=True))
    c.drawLine(b0 + 12, 0, tip - 10, 0, skia.Paint(Color=skia.Color(255, 255, 255, int(150 * alpha)), StrokeWidth=2, AntiAlias=True))
    gd = skia.Rect(b0 - 2, -24, b0 + 9, 24)
    c.drawRRect(skia.RRect.MakeRectXY(gd, 4, 4), skia.Paint(Color=C(col, int(255 * alpha)), AntiAlias=True))
    c.drawRRect(skia.RRect.MakeRectXY(gd, 4, 4), skia.Paint(Color=skia.Color(15, 15, 22, int(220 * alpha)), Style=skia.Paint.kStroke_Style, StrokeWidth=3, AntiAlias=True))
    c.restore()


class DuelShow(Base):
    theme = 'duel'
    slow_len, fz_len, end_len = 1.0, 0.7, 3.2
    lerp_arrays = ('blen',)
    angle_arrays = ('ang',)
    roar = True

    def __init__(s, sim, ep, side, story):
        s.side = side                  # side[i] = (code, name, col)
        s.story = story
        super().__init__(sim, ep)
        s.dhp = np.array([100.0, 100.0]); s.ghp = np.array([100.0, 100.0]); s.ghost_t = np.array([-9.0, -9.0])
        s.prev_ang = None
        s.hp_now = np.array([100.0, 100.0]); s.lead = 0; s.maxdef = [0.0, 0.0]
        s.w = sim.winner

    def focus(s, st):
        return np.array([CX, CY])

    def on_event(s, et, kind, d, t):
        if kind == 'hit':
            v = d['vic']; a = d['att']
            s.hp_now[v] = d['hp']; s.ghost_t[v] = t
            s.burst(d['x'], d['y'], (255, 70, 70), 22, 600); s.burst(d['x'], d['y'], WHITE, 10, 400)
            s.shake = max(s.shake, 9); s.count_pulse = t
            big = d['dmg'] >= 13
            s.floats.append((t, d['x'], d['y'], f"-{int(d['dmg'])}", (255, 230, 60) if big else (255, 80, 80), 74 if big else 58))
            # comeback detection
            diff = float(s.hp_now[0] - s.hp_now[1])
            for i in (0, 1):
                s.maxdef[i] = max(s.maxdef[i], (s.hp_now[1 - i] - s.hp_now[i]))
            l = (diff > 0) - (diff < 0)
            if l and l != s.lead:
                newl = 0 if l > 0 else 1
                if s.lead and s.maxdef[newl] >= 12 and s.hp_now[v] > 0:
                    s.banner = (t, 'COMEBACK!', s.side[newl][2]); s.maxdef = [0.0, 0.0]
                s.lead = l
        elif kind == 'clash':
            s.burst(d['x'], d['y'], (255, 240, 160), 26, 700)
            s.floats.append((t, d['x'], d['y'], 'CLANG!', (255, 255, 255), 56)); s.shake = max(s.shake, 6)
        elif kind == 'twist':
            s.banner = (t, d['text'], (255, 40, 90))

    def draw_arena(s, c, st, ts, t):
        R = st['R']; th = s.th
        rect = skia.Rect(CX - R, CY - R, CX + R, CY + R)
        c.drawOval(rect, skia.Paint(Color=skia.Color(0, 0, 0, 70), AntiAlias=True))
        c.drawOval(rect, skia.Paint(Color=C(th['ring'], 190), Style=skia.Paint.kStroke_Style, StrokeWidth=24, AntiAlias=True,
                                     MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14)))
        c.drawOval(rect, skia.Paint(Color=C(th['ring']), Style=skia.Paint.kStroke_Style, StrokeWidth=12, AntiAlias=True))
        p = skia.Paint(Color=skia.Color(255, 255, 255, 22), Style=skia.Paint.kStroke_Style, StrokeWidth=4, AntiAlias=True)
        c.drawCircle(CX, CY, 90, p); c.drawLine(CX - R + 20, CY, CX + R - 20, CY, p)

    def draw_balls(s, c, st, ts, t, dts):
        sim = s.sim; r = sim.r
        pos, alive, ang, blen = st['pos'], st['alive'], st['ang'], st['blen']
        if s.prev_ang is None: s.prev_ang = ang.copy()
        dang = (ang - s.prev_ang + np.pi) % (2 * np.pi) - np.pi
        s.prev_ang = ang.copy()
        for i in (0, 1):
            col = s.side[i][2]
            if not alive[i]:
                age = s.dep - sim.dead_t[i]
                if age < 0.6:
                    u = age / 0.6
                    img = s.art.flag(s.side[i][0], r)
                    c.save(); c.translate(pos[i][0], pos[i][1]); c.scale(1 + 0.5 * u, 1 + 0.5 * u)
                    c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=max(0, 1 - u))); c.restore()
                continue
            tr = s.trails[i]
            if not tr or (tr[-1][0] - pos[i][0]) ** 2 + (tr[-1][1] - pos[i][1]) ** 2 > 4: tr.append((pos[i][0], pos[i][1]))
            if len(tr) > 9: tr.pop(0)
            if len(tr) > 1:
                pp = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)
                for k in range(1, len(tr)):
                    u = k / len(tr); pp.setColor(C(col, int(80 * u))); pp.setStrokeWidth(r * 1.3 * u)
                    c.drawLine(tr[k - 1][0], tr[k - 1][1], tr[k][0], tr[k][1], pp)
            # blade swoosh ghosts
            if abs(dang[i]) > 1e-4:
                for k in range(4, 0, -1):
                    draw_blade(c, pos[i][0], pos[i][1], ang[i] - dang[i] * k * 1.6, r, blen[i], col, 0.10 * (5 - k) / 4)
            draw_blade(c, pos[i][0], pos[i][1], ang[i], r, blen[i], col)
            low = s.dhp[i] <= 25
            if low:
                pulse = 0.5 + 0.5 * math.sin(ts * 14)
                c.drawCircle(pos[i][0], pos[i][1], r + 10, skia.Paint(Color=C(RED, int(120 + 100 * pulse)), Style=skia.Paint.kStroke_Style, StrokeWidth=12, AntiAlias=True,
                             MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 8)))
            img = s.art.flag(s.side[i][0], r)
            c.drawImage(img, pos[i][0] - img.width() / 2, pos[i][1] - img.height() / 2, SAMP)
            c.drawCircle(pos[i][0], pos[i][1], r + 4, skia.Paint(Color=C(col), Style=skia.Paint.kStroke_Style, StrokeWidth=8, AntiAlias=True))

    def draw_labels(s, c, st, t):
        S = s.cam[0]
        for i in (0, 1):
            if not st['alive'][i]: continue
            x, y = s.w2s(*st['pos'][i]); rs = s.sim.r * S
            text(c, s.side[i][1].upper(), x, y + rs + 44, 34, C(s.side[i][2]), tf=TF_B, stroke=8, shadow=False)

    def draw_popups(s, c, st, t):
        S = s.cam[0]
        for t0, x, y, msg, col, size in s.floats:
            age = t - t0
            if age < 0 or age > 0.75: continue
            sx, sy = s.w2s(x, y)
            a = 1 if age < 0.5 else 1 - (age - 0.5) / 0.25
            sc = ease_back(min(1, age / 0.14))
            c.save(); c.translate(sx, sy - 40 - 110 * age); c.rotate(-6); c.scale(sc, sc)
            text(c, msg, 0, 0, size, C(col, int(255 * a)), tf=TF_B, stroke=10, shadow=False)
            c.restore()

    def hp_bar(s, c, i, t, st):
        code, name, col = s.side[i]
        y0, h = 338, 42
        x0, x1 = (124, 506) if i == 0 else (574, 956)
        full = x1 - x0
        # smooth display hp + lagging ghost
        tgt = s.hp_now[i]
        s.dhp[i] += (tgt - s.dhp[i]) * 0.35
        if t - s.ghost_t[i] > 0.45: s.ghp[i] += (s.dhp[i] - s.ghp[i]) * 0.12
        c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(x0 - 5, y0 - 5, x1 + 5, y0 + h + 5), 12, 12), skia.Paint(Color=skia.Color(0, 0, 0, 200), AntiAlias=True))
        def seg(v, color):
            w = full * max(0, v) / 100
            rect = skia.Rect(x0, y0, x0 + w, y0 + h) if i == 0 else skia.Rect(x1 - w, y0, x1, y0 + h)
            c.drawRRect(skia.RRect.MakeRectXY(rect, 8, 8), skia.Paint(Color=color, AntiAlias=True))
        seg(s.ghp[i], skia.Color(255, 245, 200, 230))
        low = s.dhp[i] <= 25
        fl = 0.5 + 0.5 * math.sin(t * 16)
        bc = C(RED) if low and fl > 0.5 else C(col)
        seg(s.dhp[i], bc)
        hv = int(round(max(0, tgt)))
        tx = x1 - 14 if i == 0 else x0 + 14
        text(c, str(hv), tx, y0 + h - 9, 34, skia.ColorWHITE, tf=TF_B, align='r' if i == 0 else 'l', stroke=6, shadow=False)
        img = s.art.flag(code, 36)
        fx_ = 66 if i == 0 else W - 66
        c.drawCircle(fx_, y0 + h / 2, 40, skia.Paint(Color=C(col), AntiAlias=True))
        c.drawImage(img, fx_ - img.width() / 2, y0 + h / 2 - img.height() / 2, SAMP)
        nm = name.upper()
        text(c, nm, x0 if i == 0 else x1, y0 - 12, 30, skia.ColorWHITE, tf=TF_B, align='l' if i == 0 else 'r', stroke=6, shadow=False)
        dmg = int(st['dmg'][i]) if 'dmg' in st else 8
        if low:
            text(c, 'CRITICAL!', x0 if i == 0 else x1, y0 + h + 44, 34, C(RED, int(150 + 105 * fl)), tf=TF_B, align='l' if i == 0 else 'r', stroke=6, shadow=False)
        else:
            text(c, f"SWORD DMG {dmg}", x0 if i == 0 else x1, y0 + h + 40, 26, C(CYAN), tf=TF_X, align='l' if i == 0 else 'r', stroke=5, shadow=False)

    def draw_hud(s, c, st, t):
        a, b = s.side
        s.draw_title(c, f"{a[1].upper()} VS {b[1].upper()}", f"RIVALRY DUEL  ·  EP {s.ep['ep']}", c1=WHITE, c2=GOLD)
        for i in (0, 1): s.hp_bar(c, i, t, st)
        text(c, 'VS', W / 2, 372, 34, C(GOLD), tf=TF_B, stroke=6, shadow=False)
        s.draw_banner(c, t)

    def draw_freeze(s, c, tt):
        if not getattr(s, '_won', False):
            s._won = True
            x, y = s.sim.frames[-1]['pos'][1 - s.w]
            for cc in (RED, GOLD, WHITE): s.burst(x, y, cc, 30, 950)
        s.freeze_text(c, tt, 'K.O.!', (255, 70, 60), sub=f"{s.side[s.w][1].upper()} WINS", glow=GOLD)

    def draw_end(s, c, tt):
        w = s.w; code, name, col = s.side[w]
        a = s.end_bg(c, tt)
        rays(c, ECX, 600, tt, a, cols=(col, GOLD), n=16)
        medal(c, s.art, code, ECX, 600, 112, ease_back(min(1, tt / 0.3)))
        s.confetti(c, [col, GOLD, WHITE], 150, 2, tt)
        hs = ease_back(min(1, max(0, tt - 0.08) / 0.3))
        m = f"{name.upper()} WINS!"
        text(c, m, ECX, 818, fit(m, 96, 840), C(GOLD), stroke=12, scale=hs)
        whp = int(round(s.sim.hp[w]))
        if tt > 0.22:
            u = ease_back(min(1, (tt - 0.22) / 0.25))
            m2 = f"WITH ONLY {whp} HP LEFT" if whp <= 30 else f"WITH {whp} HP LEFT"
            text(c, m2, ECX, 884, fit(m2, 50, 820), skia.ColorWHITE, tf=TF_B, stroke=9, scale=u)
        if tt > 0.4:
            u = ease_back(min(1, (tt - 0.4) / 0.25))
            h = s.sim.hits
            m3 = f"HITS LANDED  {h[0]} - {h[1]}"
            text(c, m3, ECX, 948, 40, C(CYAN), tf=TF_X, stroke=7, scale=u)
            for i in (0, 1):
                img = s.art.flag(s.side[i][0], 26)
                xx = ECX + (-1 if i == 0 else 1) * (measure(m3, 40) / 2 + 44)
                c.save(); c.translate(xx, 934); c.scale(u, u); c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP); c.restore()
        s.cta(c, tt, 'WHO WINS THE REMATCH?', f"SUBSCRIBE FOR EP {s.ep['ep'] + 1}", 0.9)
        a_, b_ = s.side
        s.draw_title(c, f"{a_[1].upper()} VS {b_[1].upper()}", f"RIVALRY DUEL  ·  EP {s.ep['ep']}", c1=WHITE, c2=GOLD)

    def sfx(s, add, o):
        sim = s.sim
        for et, kind, d in sim.events:
            to = o(et)
            if kind == 'hit':
                add(noise(0.14, 0.42, 26, 0.95, 71), to)
                add(tone(95, 0.2, 0.55, 16, (1, 0.4)), to)
                add(tone(mid(76 + min(12, int(d['dmg']) - 8)), 0.25, 0.12, 12, (1, 0.3)), to + 0.01)
                if d['hp'] <= 25: add(tone(mid(45), 0.5, 0.3, 6, (1, 0.5)), to)
            elif kind == 'clash':
                f0 = 740
                for k, (m_, dc, v) in enumerate([(1, 5, 0.15), (2.76, 7, 0.09), (5.4, 10, 0.06), (8.93, 13, 0.04)]):
                    add(tone(f0 * m_, 0.9, v, dc, (1,)), to)
                add(noise(0.05, 0.3, 60, 0.95, 72), to)
            elif kind == 'bounce':
                add(tone(170, 0.09, 0.18, 30, (1, 0.3)), to)
            elif kind == 'bump':
                add(tone(130, 0.14, 0.32, 20, (1, 0.4)), to)
            elif kind == 'twist':
                n = int(SR * 0.5); tt = np.arange(n) / SR
                add((np.sin(2 * np.pi * (300 + 900 * tt / 0.5) * tt) * 0.18 * (1 - tt / 0.5)).astype(np.float32), to)
            elif kind == 'ko':
                for k, f in enumerate((523, 659, 784)):
                    add(tone(f, 1.4, 0.10, 2.5, (1, 0.5, 0.2)), to + 0.05 + k * 0.04)


def run_duel(a):
    ep_n = a.ep
    pair = RIVALRIES.get(ep_n, RIVALRIES[1 + (ep_n - 1) % 4])
    seed0 = a.seed if a.seed is not None else 3131 + ep_n * 7919
    score, seed, sim, story = duel_direct(seed0, a.tries)
    w = sim.winner
    side = [None, None]; side[w] = pair[0]; side[1 - w] = pair[1]       # pair[0] wins this episode
    sim.codes = [x[0] for x in side]; sim.names = [x[1] for x in side]
    rd = DuelShow(sim, dict(ep=ep_n, seed=seed), side, story)
    meta = dict(show='duel', ep=ep_n, seed=seed, score=round(score, 2), winner=side[w][1], loser=side[1 - w][1],
                hits=sim.hits, dur=round(rd.ntot / FPS, 2), **story)
    return rd, meta


# ═════════════════════════ 4. PICK ONE (ring escape race) ═════════════════════════
PICK_EPS = {1: ['us', 'in', 'br', 'ph', 'id', 'mx', 'jp', 'tr'],
            2: ['gb', 'de', 'fr', 'es', 'it', 'pl', 'nl', 'pt'],
            3: ['ng', 'eg', 'ma', 'za', 'ke', 'gh', 'dz', 'sa'],
            4: ['kr', 'cn', 'vn', 'th', 'pk', 'bd', 'my', 'au']}


class PickSim(gen.Sim):
    def __init__(s, seed, n=8, r=27.0, rings=5, r_in=170.0):
        s.mode = 'race'; s.rng = rng = random.Random(seed)
        s.n = n; s.codes = [c for c, _ in gen.COUNTRIES[:n]]; s.names = [nm for _, nm in gen.COUNTRIES[:n]]
        s.r = r; s.T = rng.uniform(14.5, 16.0); s.duel_hold = 1.5
        s.speed = rng.uniform(540, 600)
        s.alive = np.ones(n, bool); s.R = R0; s.t = 0.0; s.events, s.frames = [], []
        s.p = 0.5; s.spin = rng.choice([-1, 1]) * rng.uniform(1.0, 1.4); s.gap_ang = rng.uniform(0, 2 * math.pi)
        s.boost = 1.0; s.twist_done = False; s.winner = None
        s.dead_t = np.full(n, -1.0); s.exit_v = np.zeros((n, 2))
        s.rings = [dict(r=rr, alive=True, ang=rng.uniform(0, 6.28), spin=(1 if k % 2 == 0 else -1) * rng.uniform(1.1, 1.7))
                   for k, rr in enumerate(np.linspace(r_in, R0, rings))]
        spawn_r = r_in - r - 8
        pos = []
        while len(pos) < n:
            a = rng.uniform(0, 2 * math.pi); d = math.sqrt(rng.random()) * spawn_r
            p = (CX + d * math.cos(a), CY + d * math.sin(a))
            if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > (2.2 * r) ** 2 for q in pos): pos.append(p)
        s.pos = np.array(pos, float)
        ang = np.array([rng.uniform(0, 2 * math.pi) for _ in range(n)])
        s.vel = np.stack([np.cos(ang), np.sin(ang)], 1) * s.speed
        s.hw = 0.35; s.last_bounce = -1; s.last_hit = -1

    def director(s):
        k = sum(1 for q in s.rings if q['alive']); nr = len(s.rings)
        tgt = nr * (1 - min(1, s.t / s.T)) ** 1.05
        want = 0.30 + 0.24 * (k - tgt)
        if k == 1:
            if not hasattr(s, 'duel_t'): s.duel_t = s.t
            want = 0.15 if s.t - s.duel_t < s.duel_hold else 1.0
        if s.t < 0.6: want = 0.2                       # everyone gets a look at the start
        want = max(0.02, min(1.0, want))
        s.p += (want - s.p) * 0.04

    def run(s):
        ok = super().run()
        st = dict(pos=s.pos.copy(), alive=s.alive.copy(), gap=s.gap_ang, hw=s.hw, R=s.R, t=s.t, hole=0, cov=0,
                  rings=[(q['r'], q['alive'], q['ang']) for q in s.rings])
        s.frames.append(st)
        return ok


def pick_direct(seed0, tries):
    best = None
    for k in range(tries):
        seed = seed0 + k * 1013
        sim = PickSim(seed)
        if not sim.run(): continue
        dur = len(sim.frames) * DT
        if not (12.5 <= dur <= 18.5): continue
        br = [d['who'] for et, kd, d in sim.events if kd == 'shatter']
        changes = sum(1 for a_, b_ in zip(br, br[1:]) if a_ != b_)
        score = 2 * len(set(br)) + 1.5 * changes - 0.4 * abs(dur - 15.0) + (2 if br and br[-1] not in br[:-1] else 0)
        if best is None or score > best[0]:
            best = (score, seed, sim, dict(breakers=len(set(br)), changes=changes))
    return best


GRID_X = [212, 412, 612, 812]
GRID_Y = [770, 1040]


class PickShow(Base):
    theme = 'pick'
    slow_len, fz_len, end_len, pre_len = 0.9, 0.6, 3.2, 1.5
    intro = 0.0
    lerp_scalars = ('R', 't', 'hw')

    def __init__(s, sim, ep, story):
        s.story = story
        super().__init__(sim, ep)
        s.lead = None; s.lead_t = -9.0

    def state_at(s, ts):
        st = super().state_at(ts)
        fr = s.sim.frames; k = int(ts / DT + 1e-9)
        if k < len(fr) - 1:
            u = ts / DT - k; a, b = fr[k]['rings'], fr[k + 1]['rings']
            st['rings'] = [(ra[0], ra[1], ra[2] + ((rb[2] - ra[2] + math.pi) % (2 * math.pi) - math.pi) * u) for ra, rb in zip(a, b)]
        return st

    def on_event(s, et, kind, d, t):
        sim = s.sim
        if kind == 'shatter':
            rr = d['r']; col = s.ring_col(d['k'])
            for k in range(46):
                a = s.rng.uniform(0, 6.283)
                s.shards.append([CX + math.cos(a) * rr, CY + math.sin(a) * rr, math.cos(a) * s.rng.uniform(150, 600), math.sin(a) * s.rng.uniform(150, 600),
                                 0.9, s.rng.uniform(0, 6.28), s.rng.uniform(-9, 9), col])
            i = d['who']; s.lead = i; s.lead_t = t
            left = len(sim.rings) - d['k'] - 1
            if left > 0:
                s.toasts.append((t, [sim.codes[i]], f"{sim.names[i].upper()} BROKE RING {d['k'] + 1}!", None))
            s.count_pulse = t; s.shake = max(s.shake, 10)
        elif kind == 'twist':
            s.banner = (t, d['text'], (255, 40, 90))

    def ring_col(s, k):
        th = s.th; u = k / max(1, len(s.sim.rings) - 1)
        return tuple(th['ring'][j] + (th['ring2'][j] - th['ring'][j]) * u for j in range(3))

    def draw_arena(s, c, st, ts, t):
        glowp = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap,
                           MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14))
        solid = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)
        hw = st['hw']
        inner = next((k for k, q in enumerate(st['rings']) if q[1]), None)
        for k, (rr, alive, ang) in enumerate(st['rings']):
            if not alive: continue
            col = s.ring_col(k); rect = skia.Rect(CX - rr, CY - rr, CX + rr, CY + rr)
            w = 11 if k == inner else 8; al = 255 if k == inner else 150
            glowp.setColor(C(col, int(al * 0.7))); glowp.setStrokeWidth(w + 10)
            c.drawArc(rect, math.degrees(ang + hw), math.degrees(2 * math.pi - 2 * hw), False, glowp)
            solid.setColor(C(col, al)); solid.setStrokeWidth(w)
            c.drawArc(rect, math.degrees(ang + hw), math.degrees(2 * math.pi - 2 * hw), False, solid)
            if k == inner:
                for e in (ang - hw, ang + hw):
                    c.drawCircle(CX + math.cos(e) * rr, CY + math.sin(e) * rr, 9, skia.Paint(Color=skia.ColorWHITE, AntiAlias=True))

    def draw_balls(s, c, st, ts, t, dts):
        if s.phase == 'pre': return
        sim = s.sim; r = sim.r; pos = st['pos']
        for i in range(sim.n):
            tr = s.trails[i]
            if not tr or (tr[-1][0] - pos[i][0]) ** 2 + (tr[-1][1] - pos[i][1]) ** 2 > 4: tr.append((pos[i][0], pos[i][1]))
            if len(tr) > 9: tr.pop(0)
            lead = i == s.lead
            if len(tr) > 1:
                pp = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)
                for k in range(1, len(tr)):
                    u = k / len(tr); pp.setColor(C(GOLD if lead else WHITE, int((110 if lead else 65) * u))); pp.setStrokeWidth(r * 1.4 * u)
                    c.drawLine(tr[k - 1][0], tr[k - 1][1], tr[k][0], tr[k][1], pp)
            img = s.art.flag(sim.codes[i], r)
            c.drawImage(img, pos[i][0] - img.width() / 2, pos[i][1] - img.height() / 2, SAMP)
            if lead:
                c.drawCircle(pos[i][0], pos[i][1], r + 3.5, skia.Paint(Color=C(GOLD), Style=skia.Paint.kStroke_Style, StrokeWidth=6, AntiAlias=True))

    def draw_labels(s, c, st, t):
        sim = s.sim; S = s.cam[0]
        for i in range(sim.n):
            x, y = s.w2s(*st['pos'][i]); rs = sim.r * S
            col = C(GOLD) if i == s.lead else skia.ColorWHITE
            text(c, sim.names[i].upper(), x, y + rs + 24, 22, col, tf=TF_B, stroke=6, shadow=False)

    def grid_pos(s, i):
        return GRID_X[i % 4], GRID_Y[i // 4]

    def draw_pre(s, c, t):
        sim = s.sim
        fly0 = s.pre_len - 0.42
        u = smooth((t - fly0) / 0.42)
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(4, 8, 16, int(215 * (1 - u)))))
        a = 1 - u
        text(c, 'PICK ONE', W / 2, 300, 150, C(GOLD, int(255 * a)), stroke=14)
        text(c, 'BEFORE IT STARTS', W / 2, 384, 66, skia.Color(255, 255, 255, int(255 * a)), stroke=10)
        S = VS
        for i in range(sim.n):
            gx, gy = s.grid_pos(i)
            bob = math.sin(t * 6 + i * 0.8) * 6
            wx, wy = sim.frames[0]['pos'][i]
            sx, sy = (wx - CX) * S + VCX, (wy - CY) * S + VCY
            x = gx + (sx - gx) * u; y = gy + bob * (1 - u) + (sy - gy - bob * (1 - u)) * u
            rr = 64 + (sim.r * S - 64) * u
            img = s.art.flag(sim.codes[i], 64)
            sc = rr / 64
            c.save(); c.translate(x, y); c.scale(sc, sc); c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP); c.restore()
            if a > 0.05:
                text(c, sim.names[i].upper(), gx, gy + 112, fit(sim.names[i].upper(), 30, 190, TF_B), skia.Color(255, 255, 255, int(255 * a)), tf=TF_B, stroke=7, shadow=False)
        # countdown 3-2-1
        k = int(t / 0.5)
        if k < 3 and a > 0.05:
            tt = t - k * 0.5
            sc = 0.7 + 0.3 * ease_back(min(1, tt / 0.16))
            text(c, str(3 - k), W / 2, 1360, 170, C(PINK, int(255 * a)), stroke=14, scale=sc)

    def draw_hud(s, c, st, t):
        sim = s.sim
        s.draw_title(c, 'FIRST OUT WINS', 'DID YOU PICK THE WINNER?')
        if s.lead is not None:
            chip(c, s.art, W / 2, 342, f"LEADER: {sim.names[s.lead].upper()}", (150, 105, 0), 29, sim.codes[s.lead])
        else:
            chip(c, s.art, W / 2, 342, f"{sim.n} FLAGS  ·  {len(sim.rings)} RINGS", (40, 120, 210), 29)
        k = sum(1 for q in st['rings'] if q[1])
        if s.phase == 'freeze': k = 0
        s.draw_counter(c, k, t, 'RINGS LEFT')
        fresh = s.draw_toast(c, t, 540)
        if k == 1 and not fresh and s.phase == 'sim':
            sc2 = 1 + 0.05 * math.sin(t * 14)
            c.save(); c.translate(W / 2, 540); c.scale(sc2, sc2); c.translate(-W / 2, -540)
            pill_text(c, s.art, W / 2, 540, 'LAST RING!', (255, 40, 90), 42)
            c.restore()
        go = t - s.t_sim0
        if 0 <= go < 0.55:
            sc = ease_back(min(1, go / 0.15)); al = 1 if go < 0.4 else 1 - (go - 0.4) / 0.15
            text(c, 'GO!', W / 2, VCY + 60, 190, C(GOLD, int(255 * al)), stroke=16, scale=sc)
        s.draw_banner(c, t)

    def draw_freeze(s, c, tt):
        w = s.sim.winner
        if not getattr(s, '_won', False):
            s._won = True
            x, y = s.sim.frames[-1]['pos'][w]
            for cc in (GOLD, WHITE, CYAN): s.burst(x, y, cc, 26, 900)
        s.freeze_text(c, tt, 'ESCAPED!', GOLD, sub=f"{s.sim.names[w].upper()} WINS", glow=(255, 90, 200))

    def draw_end(s, c, tt):
        sim = s.sim; w = sim.winner
        a = s.end_bg(c, tt)
        rays(c, ECX, 600, tt, a, cols=(GOLD, CYAN), n=16)
        medal(c, s.art, sim.codes[w], ECX, 600, 112, ease_back(min(1, tt / 0.3)))
        s.confetti(c, [GOLD, WHITE, CYAN, (255, 90, 200)], 150, 2, tt)
        hs = ease_back(min(1, max(0, tt - 0.08) / 0.3))
        m = f"{sim.names[w].upper()} WINS!"
        text(c, m, ECX, 818, fit(m, 96, 840), C(GOLD), stroke=12, scale=hs)
        if tt > 0.22:
            u = ease_back(min(1, (tt - 0.22) / 0.25)); m2 = f"DID YOU PICK {sim.names[w].upper()}?"
            text(c, m2, ECX, 884, fit(m2, 50, 820), skia.ColorWHITE, tf=TF_B, stroke=9, scale=u)
        sp = 92; x0 = ECX - sp * (sim.n - 1) / 2
        for k in range(sim.n):
            u = ease_back(min(1, max(0, (tt - 0.4 - k * 0.05) / 0.2)))
            if u <= 0: continue
            win = k == w; rr = 36 if win else 27
            img = s.art.flag(sim.codes[k], rr)
            c.save(); c.translate(x0 + k * sp, 990); c.scale(u, u)
            if win: c.drawCircle(0, 0, rr + 6, skia.Paint(Color=C(GOLD), AntiAlias=True))
            c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=1.0 if win else 0.45))
            c.restore()
            if u > 0.8:
                nm_ = sim.names[k].upper()
                text(c, nm_, x0 + k * sp, 1060, fit(nm_, 20, 88, TF_X), C(GOLD) if win else skia.Color(185, 190, 205), tf=TF_X, shadow=False, stroke=4)
        s.cta(c, tt, 'COMMENT YOUR PICK', f"SUBSCRIBE FOR RACE {s.ep['ep'] + 1}", 1.0)
        s.draw_title(c, 'FIRST OUT WINS', 'DID YOU PICK THE WINNER?')

    def sfx(s, add, o):
        sim = s.sim
        for k in range(3):
            add(tone(880, 0.16, 0.25, 18, (1, 0.3)), k * 0.5)
        add(tone(1320, 0.5, 0.25, 6, (1, 0.4)), s.pre_len)
        for nn in (60, 64, 67, 72):
            add(tone(mid(nn), 0.6, 0.08, 4, (1, 0.5, 0.2)), s.pre_len)
        bounce_music(add, o, sim.events)
        shat = noise(0.5, 0.45, 9, 0.8, 2) + tone(1568, 0.5, 0.15, 7) + tone(2093, 0.5, 0.1, 8)
        hit = tone(1200, 0.05, 0.08, 70, (1,))
        for et, kind, d in sim.events:
            to = o(et)
            if kind == 'hit': add(hit, to)
            elif kind == 'shatter':
                add(shat, to); add(tone(mid(72 + d['k'] * 2), 0.5, 0.2, 5), to)
            elif kind == 'twist':
                sw = np.arange(int(SR * 0.5)) / SR
                add((np.sin(2 * np.pi * (300 + 900 * sw / 0.5) * sw) * 0.18 * (1 - sw / 0.5)).astype(np.float32), to)


def run_pick(a):
    ep_n = a.ep
    codes = PICK_EPS.get(ep_n, PICK_EPS[1 + (ep_n - 1) % 4])
    seed0 = a.seed if a.seed is not None else 5151 + ep_n * 7919
    score, seed, sim, story = pick_direct(seed0, a.tries)
    rng = random.Random(seed); cc = list(codes); rng.shuffle(cc)
    sim.codes = cc; sim.names = [NAMES.get(x, x.upper()) for x in cc]
    rd = PickShow(sim, dict(ep=ep_n, seed=seed), story)
    meta = dict(show='pick', ep=ep_n, seed=seed, score=round(score, 2), winner=sim.names[sim.winner], dur=round(rd.ntot / FPS, 2), **story)
    return rd, meta


# ───────────────────────── main ─────────────────────────
SHOWS = {'continent': run_continent, 'absorb': run_absorb, 'duel': run_duel, 'pick': run_pick}


def render(rd, out, meta, preview=False, picks=None):
    print(json.dumps(meta), flush=True)
    if preview:
        pk = set(picks or [])
        T = rd.ntot
        pk |= {0, 10, 30, 60, rd.npre + rd.nsim // 4, rd.npre + rd.nsim // 2, rd.npre + 3 * rd.nsim // 4, rd.npre + rd.nsim - 30,
               rd.npre + rd.nsim + 6, rd.npre + rd.nsim + rd.nfz - 4, rd.npre + rd.nsim + rd.nfz + 40, rd.npre + rd.nsim + rd.nfz + 90, T - 25, T - 1}
        for fi in range(T):
            arr = rd.frame(fi)
            if fi in pk:
                skia.Image.fromarray(arr, colorType=skia.kRGBA_8888_ColorType).save(f"{out}_{fi:04d}.png")
        return
    wav = out + '.wav'
    build_audio(rd, wav)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
           '-i', wav, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p', '-profile:v', 'high',
           '-g', '120', '-r', str(FPS), '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.84:level=disabled', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
           '-movflags', '+faststart', '-shortest', out]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(rd.ntot):
        pr.stdin.write(rd.frame(fi).tobytes())
    pr.stdin.close(); pr.wait(); os.remove(wav)
    json.dump(meta, open(out + '.json', 'w'))
    print('DONE', out, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('show', choices=sorted(SHOWS)); ap.add_argument('out')
    ap.add_argument('--ep', type=int, default=1); ap.add_argument('--seed', type=int); ap.add_argument('--tries', type=int, default=12)
    ap.add_argument('--preview', action='store_true')
    a = ap.parse_args()
    rd, meta = SHOWS[a.show](a)
    render(rd, a.out, meta, a.preview)


if __name__ == '__main__':
    main()
