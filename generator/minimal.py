#!/usr/bin/env python3
"""Last Flag Standing - minimal / editorial style experiment.

Light paper background, thin lines, one red accent, Inter typography.
Countries are soap bubbles; touching the red pins on the wall pops them.
Sound: bubble pops only (no music).  Winner is pure physics (labels shuffled before the outcome is known).

usage: minimal.py OUT.mp4 [--seed N] [--tries N] [--preview]
"""
import os, sys, math, json, random, argparse, wave, subprocess
import numpy as np
import skia
import gen
from gen import W, H, FPS, DT, CX, CY, SR
from series3 import finalize, finish_order, smooth

FONT = '/usr/share/fonts/opentype/inter/'
TFD_B = skia.Typeface.MakeFromFile(FONT + 'InterDisplay-Bold.otf')
TFD_S = skia.Typeface.MakeFromFile(FONT + 'InterDisplay-SemiBold.otf')
TF_S = skia.Typeface.MakeFromFile(FONT + 'Inter-SemiBold.otf')
TF_M = skia.Typeface.MakeFromFile(FONT + 'Inter-Medium.otf')

BG = (242, 241, 237)
INK = (20, 20, 22)
GREY = (120, 120, 124)
LIGHT = (200, 199, 195)
ACCENT = (229, 72, 77)
SAMP = skia.SamplingOptions(skia.FilterMode.kLinear)

COUNTRIES = [('us', 'United States', 'USA'), ('in', 'India', 'IND'), ('br', 'Brazil', 'BRA'), ('id', 'Indonesia', 'IDN'),
             ('mx', 'Mexico', 'MEX'), ('ph', 'Philippines', 'PHI'), ('jp', 'Japan', 'JPN'), ('tr', 'Türkiye', 'TUR'),
             ('pk', 'Pakistan', 'PAK'), ('de', 'Germany', 'GER'), ('gb', 'United Kingdom', 'GBR'), ('fr', 'France', 'FRA'),
             ('it', 'Italy', 'ITA'), ('es', 'Spain', 'ESP'), ('eg', 'Egypt', 'EGY'), ('ng', 'Nigeria', 'NGA'),
             ('vn', 'Vietnam', 'VIE'), ('ar', 'Argentina', 'ARG')]
OPTS = dict(n=(16, 16), n_hole=(16, 16), r_fn=lambda k: 40.0, T=(13.6, 15.2), duel_hold=0.9)
DUR = (13.0, 17.5)

SC, ACX, ACY = 1.25, 525.0, 1040.0   # world -> screen
MARGIN = 84
HOLD, END_LEN, XFADE = 0.30, 3.1, 0.25


def col(c, a=255): return skia.Color(c[0], c[1], c[2], int(a))


def txt(c, s, x, y, size, color, tf=TF_S, align='l', alpha=1.0, spacing=0.0):
    f = skia.Font(tf, size)
    if spacing:
        f.setEdging(skia.Font.Edging.kAntiAlias)
    w = f.measureText(s) + spacing * size * max(0, len(s) - 1)
    if align == 'c': x -= w / 2
    elif align == 'r': x -= w
    p = skia.Paint(Color=col(color, 255 * alpha), AntiAlias=True)
    if spacing:
        for ch in s:
            c.drawString(ch, x, y, f, p); x += f.measureText(ch) + spacing * size
    else:
        c.drawString(s, x, y, f, p)
    return w


def ease_io(u):
    u = max(0.0, min(1.0, u)); return 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def ease_out(u): u = max(0.0, min(1.0, u)); return 1 - (1 - u) ** 3


def ease_back(u):
    u = max(0.0, min(1.0, u)); c1 = 1.6; return 1 + (c1 + 1) * (u - 1) ** 3 + c1 * (u - 1) ** 2


class Flags:
    def __init__(s):
        s.cache, s.grey, s.pal = {}, {}, {}

    def img(s, code, r):
        key = (code, int(r * 2))
        if key in s.cache: return s.cache[key]
        sz = int(r * 2 + 2)
        surf = skia.Surface(sz, sz); c = surf.getCanvas(); c.clear(skia.ColorTRANSPARENT)
        dom = skia.SVGDOM.MakeFromStream(skia.Stream.MakeFromFile(os.path.join(gen.FLAGDIR, code + '.svg')))
        path = skia.Path(); path.addCircle(sz / 2, sz / 2, r)
        c.save(); c.clipPath(path, doAntiAlias=True); c.translate(sz / 2 - r, sz / 2 - r)
        dom.setContainerSize(skia.Size(2 * r, 2 * r)); dom.render(c); c.restore()
        im = surf.makeImageSnapshot(); s.cache[key] = im
        return im

    def grey_img(s, code, r):
        key = (code, int(r * 2))
        if key in s.grey: return s.grey[key]
        src = s.img(code, r)
        sz = src.width(); surf = skia.Surface(sz, sz); c = surf.getCanvas(); c.clear(skia.ColorTRANSPARENT)
        m = [0.65, 0.295, 0.055, 0, 30, 0.15, 0.795, 0.055, 0, 30, 0.15, 0.295, 0.555, 0, 30, 0, 0, 0, 1, 0]
        m = [v / 255 if i % 5 == 4 else v for i, v in enumerate(m)]
        c.drawImage(src, 0, 0, SAMP, skia.Paint(ColorFilter=skia.ColorFilters.Matrix(m)))
        im = surf.makeImageSnapshot(); s.grey[key] = im
        return im

    def palette(s, code):
        if code in s.pal: return s.pal[code]
        a = s.img(code, 40).toarray(colorType=skia.kRGBA_8888_ColorType).reshape(-1, 4)
        a = a[a[:, 3] > 250][:, :3]
        rng = np.random.default_rng(1)
        pick = a[rng.integers(0, len(a), 24)] if len(a) else np.full((24, 3), 128)
        s.pal[code] = [tuple(int(v) for v in p) for p in pick]
        return s.pal[code]


def draw_bubble(c, img, x, y, r, alpha=1.0, scale=1.0, shadow=True):
    rr = r * scale
    if shadow and alpha > 0.02:
        c.drawCircle(x, y + rr * 0.20, rr * 0.95, skia.Paint(Color=skia.Color(30, 25, 20, int(46 * alpha)), AntiAlias=True,
                     MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, rr * 0.22)))
    c.save(); c.translate(x, y); c.scale(scale, scale)
    c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=alpha))
    sheen = skia.GradientShader.MakeRadial(skia.Point(-r * 0.15, -r * 0.2), r * 1.12,
                                           [skia.Color(255, 255, 255, 0), skia.Color(255, 255, 255, int(20 * alpha)), skia.Color(255, 255, 255, int(120 * alpha))],
                                           [0, 0.62, 1])
    c.drawCircle(0, 0, r, skia.Paint(Shader=sheen, AntiAlias=True))
    c.save(); c.rotate(-38)
    c.drawOval(skia.Rect(-r * 0.24, -r * 0.80, r * 0.24, -r * 0.58), skia.Paint(Color=skia.Color(255, 255, 255, int(175 * alpha)), AntiAlias=True,
               MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, max(0.6, r * 0.035))))
    c.restore()
    c.drawCircle(0, 0, r - 1.0, skia.Paint(Color=skia.Color(255, 255, 255, int(200 * alpha)), Style=skia.Paint.kStroke_Style, StrokeWidth=2.0, AntiAlias=True))
    c.drawCircle(0, 0, r + 0.6, skia.Paint(Color=skia.Color(0, 0, 0, int(34 * alpha)), Style=skia.Paint.kStroke_Style, StrokeWidth=1.2, AntiAlias=True))
    c.restore()


class Minimal:
    def __init__(s, sim, labels):
        s.sim = sim; s.lab = labels; s.fl = Flags(); s.rng = random.Random(3)
        s.order = finish_order(sim)
        s.byplace = {p: i for i, p in s.order.items()}
        s.t_end = (len(sim.frames) - 1) * DT
        s.ts0 = s.t_end - 0.55
        s.tmap = s.build_tmap(0.42)
        s.nsim, s.nhold, s.nend = len(s.tmap), int(HOLD * FPS), int(END_LEN * FPS)
        s.ntot = s.nsim + s.nhold + s.nend
        s.total = s.ntot / FPS
        s.evq = sorted(sim.events, key=lambda e: e[0]); s.ei = 0
        s.pops, s.drops, s.tracker = [], [], []
        s.prev_ts, s.wc = 0.0, 0.0
        s.count_prev, s.count_t = sim.n, -1
        s.surf = skia.Surface(W, H)
        s.frame0 = None
        s.bg = s.make_bg()

    def build_tmap(s, rate):
        out, ts = [], 0.0
        while ts < s.t_end - 1e-9:
            out.append(ts)
            u = smooth((ts - (s.ts0 - 0.2)) / 0.2)
            ts += DT * (1 - (1 - rate) * u)
        out.append(s.t_end)
        return np.array(out)

    def out_time(s, ts):
        return float(np.interp(ts, s.tmap, np.arange(len(s.tmap)) * DT))

    def make_bg(s):
        surf = skia.Surface(W, H); c = surf.getCanvas()
        c.clear(col(BG))
        g = skia.GradientShader.MakeRadial(skia.Point(ACX, ACY), 900, [skia.Color(255, 255, 255, 120), skia.Color(255, 255, 255, 0)], [0, 1])
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Shader=g))
        return surf.makeImageSnapshot()

    def state_at(s, ts):
        fr = s.sim.frames; k = int(ts / DT + 1e-9)
        if k >= len(fr) - 1: return dict(fr[-1])
        u = ts / DT - k; a, b = fr[k], fr[k + 1]
        st = dict(a)
        st['pos'] = a['pos'] + (b['pos'] - a['pos']) * u
        st['gap'] = a['gap'] + ((b['gap'] - a['gap'] + math.pi) % (2 * math.pi) - math.pi) * u
        for key in ('R', 'cov', 't'): st[key] = a[key] + (b[key] - a[key]) * u
        return st

    def camera(s, t, ts, st):
        S = SC * (1 + 0.03 * min(1, t / max(1, s.nsim * DT)))
        F = np.array([CX, CY]); A = np.array([ACX, ACY])
        k = smooth((ts - (s.ts0 - 0.4)) / 0.6)
        if k > 0:
            al = np.where(st['alive'])[0]
            if len(al): F = F + (st['pos'][al].mean(0) - F) * 0.18 * k
            S *= 1 + 0.05 * k
        return S, F, A

    # ── events
    def process(s, ts, t):
        while s.ei < len(s.evq) and s.evq[s.ei][0] <= ts + 1e-9:
            et, kind, d = s.evq[s.ei]; s.ei += 1
            if kind != 'out': continue
            i = d['who']; code = s.lab[i][0]
            s.pops.append(dict(t=s.wc, i=i, x=d['x'], y=d['y']))
            pal = s.fl.palette(code)
            for k in range(18):
                a = s.rng.uniform(0, 2 * math.pi); v = s.rng.uniform(240, 620)
                s.drops.append([d['x'] + math.cos(a) * s.sim.r * 0.8, d['y'] + math.sin(a) * s.sim.r * 0.8,
                                math.cos(a) * v, math.sin(a) * v, s.rng.uniform(0.3, 0.55), pal[k % len(pal)], s.rng.uniform(3.0, 7.0)])
            s.tracker.append((t, i))
            s.count_prev, s.count_t = d['left'] + 1, t

    def frame(s, idx):
        sim = s.sim; t = idx * DT
        if idx < s.nsim: phase, ts = 'sim', float(s.tmap[idx])
        elif idx < s.nsim + s.nhold: phase, ts = 'hold', s.t_end
        else: phase, ts = 'end', s.t_end
        dts = ts - s.prev_ts if phase == 'sim' else DT
        s.prev_ts = ts; s.wc += dts
        st = s.state_at(ts)
        s.process(ts, t)
        c = s.surf.getCanvas()
        c.drawImage(s.bg, 0, 0)
        S, F, A = s.camera(t, ts, st)
        s.cam = (S, F, A)
        e = ease_io((t - (s.nsim + s.nhold) * DT) / 0.55) if phase == 'end' else 0.0
        c.save(); c.translate(A[0], A[1]); c.scale(S, S); c.translate(-F[0], -F[1])
        s.draw_arena(c, st, 1 - e)
        s.draw_bubbles(c, st, 1 - e, skip_winner=phase == 'end')
        s.draw_pops(c, dts)
        c.restore()
        s.draw_header(c, st, t, phase)
        if phase == 'end':
            s.draw_end(c, st, t - (s.nsim + s.nhold) * DT)
        arr = s.surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)
        if idx == 0: s.frame0 = arr.copy()
        nx = int(XFADE * FPS)
        if idx >= s.ntot - nx:
            a = (idx - (s.ntot - nx) + 1) / (nx + 1)
            arr = (arr.astype(np.float32) * (1 - a) + s.frame0.astype(np.float32) * a).astype(np.uint8)
        return arr

    # ── world
    def draw_arena(s, c, st, alpha):
        sim = s.sim; R = st['R']; cov = st['cov']
        c.drawCircle(CX, CY, R, skia.Paint(Color=col(INK, 235 * alpha), Style=skia.Paint.kStroke_Style, StrokeWidth=3.0, AntiAlias=True))
        red = skia.Paint(Color=col(ACCENT, 255 * alpha), AntiAlias=True)
        arcp = skia.Paint(Color=col(ACCENT, 255 * alpha), Style=skia.Paint.kStroke_Style, StrokeWidth=5.0, AntiAlias=True, StrokeCap=skia.Paint.kRound_Cap)
        rect = skia.Rect(CX - R, CY - R, CX + R, CY + R)
        path = skia.Path()
        for k in range(sim.arcs):
            cen = st['gap'] + k * 2 * math.pi / sim.arcs
            half = cov * math.pi / sim.arcs
            c.drawArc(rect, math.degrees(cen - half), math.degrees(2 * half), False, arcp)
            n = max(2, int(2 * half * R / 15))
            for j in range(n):
                a = cen - half + (j + 0.5) * 2 * half / n
                bw = 4.2 / R
                path.moveTo(CX + math.cos(a - bw) * R, CY + math.sin(a - bw) * R)
                path.lineTo(CX + math.cos(a) * (R - 27), CY + math.sin(a) * (R - 27))
                path.lineTo(CX + math.cos(a + bw) * R, CY + math.sin(a + bw) * R); path.close()
        c.drawPath(path, red)

    def draw_bubbles(s, c, st, alpha, skip_winner=False):
        sim = s.sim; r = sim.r; pos, alive = st['pos'], st['alive']
        f = skia.Font(TF_S, 18)
        for i in range(sim.n):
            if not alive[i]: continue
            if skip_winner and i == sim.winner: continue
            x, y = pos[i]
            draw_bubble(c, s.fl.img(s.lab[i][0], r), x, y, r, alpha)
            lbl = s.lab[i][2]; w = f.measureText(lbl)
            c.drawString(lbl, x - w / 2, y + r + 23, f, skia.Paint(Color=col((70, 70, 74), 230 * alpha), AntiAlias=True))

    def draw_pops(s, c, dts):
        r = s.sim.r
        keep = []
        for p in s.pops:
            age = s.wc - p['t']
            if age > 0.9: continue
            keep.append(p)
            code = s.lab[p['i']][0]
            if age < 0.08:   # bubble swells and vanishes
                u = age / 0.08
                draw_bubble(c, s.fl.img(code, r), p['x'], p['y'], r, alpha=1 - u, scale=1 + 0.22 * u, shadow=False)
            if age < 0.32:   # burst ring
                u = age / 0.32
                c.drawCircle(p['x'], p['y'], r * (1.05 + 0.85 * ease_out(u)),
                             skia.Paint(Color=col(INK, 150 * (1 - u)), Style=skia.Paint.kStroke_Style, StrokeWidth=4.2 * (1 - u) + 0.5, AntiAlias=True))
            if age < 0.9:    # name drifts up
                u = age / 0.9
                a = min(1, age / 0.08) * (1 - max(0, (u - 0.55) / 0.45))
                nm = s.lab[p['i']][1]; f = skia.Font(TF_S, 27); w = f.measureText(nm)
                yy = p['y'] - 8 - 36 * ease_out(u)
                c.drawString(nm, p['x'] - w / 2, yy, f, skia.Paint(Color=col(BG, 235 * a), Style=skia.Paint.kStroke_Style, StrokeWidth=7, AntiAlias=True, StrokeJoin=skia.Paint.kRound_Join))
                c.drawString(nm, p['x'] - w / 2, yy, f, skia.Paint(Color=col((30, 30, 34), 255 * a), AntiAlias=True))
        s.pops = keep
        keep = []; pp = skia.Paint(AntiAlias=True)
        for d in s.drops:
            d[0] += d[2] * dts; d[1] += d[3] * dts; fr = 0.9 ** (dts / DT); d[2] *= fr; d[3] = d[3] * fr + 900 * dts; d[4] -= dts
            if d[4] > 0:
                pp.setColor(col(d[5], 255 * min(1, d[4] * 4))); c.drawCircle(d[0], d[1], d[6] * min(1, d[4] * 4), pp); keep.append(d)
        s.drops = keep

    # ── screen
    def draw_header(s, c, st, t, phase):
        sim = s.sim
        n = int(st['alive'].sum())
        txt(c, 'LAST BUBBLE STANDING', MARGIN, 214, 25, GREY, tf=TF_S, spacing=0.14)
        txt(c, "Don't touch the pins.", MARGIN, 292, 66, INK, tf=TFD_B)
        if n == 2 and phase != 'end':
            al = [i for i in range(sim.n) if st['alive'][i]]
            sub = f"Final two: {s.lab[al[0]][1]} vs {s.lab[al[1]][1]}"
            fsz = 34 if skia.Font(TF_M, 34).measureText(sub) < 640 else 34 * 640 / skia.Font(TF_M, 34).measureText(sub)
            txt(c, sub, MARGIN, 346, fsz, ACCENT, tf=TF_M)
        else:
            txt(c, f"{sim.n} countries. One survives.", MARGIN, 346, 34, GREY, tf=TF_M)
        # counter (rolls on change)
        u = (t - s.count_t) / 0.22 if s.count_t >= 0 else 1
        c.save(); c.clipRect(skia.Rect(700, 150, W - 60, 318))
        if u < 1:
            e = ease_out(u)
            txt(c, str(s.count_prev), W - MARGIN, 290 - 60 * e, 118, INK, tf=TFD_S, align='r', alpha=1 - e)
            txt(c, str(n), W - MARGIN, 290 + 60 * (1 - e), 118, INK, tf=TFD_S, align='r', alpha=e)
        else:
            txt(c, str(n), W - MARGIN, 290, 118, INK, tf=TFD_S, align='r')
        c.restore()
        txt(c, 'remaining', W - MARGIN, 346, 28, GREY, tf=TF_M, align='r')
        # thin rule + out tracker
        c.drawLine(MARGIN, 398, W - MARGIN, 398, skia.Paint(Color=col(LIGHT), StrokeWidth=2, AntiAlias=True))
        txt(c, 'OUT', MARGIN, 470, 22, GREY, tf=TF_S, spacing=0.14)
        x0, rr, gap = MARGIN + 70, 19, 45
        for k, (te, i) in enumerate(s.tracker):
            u = ease_back(min(1, (t - te) / 0.25))
            if u <= 0: continue
            img = s.fl.grey_img(s.lab[i][0], rr)
            cx = x0 + k * gap + rr
            c.save(); c.translate(cx, 462); c.scale(u, u)
            c.drawImage(img, -img.width() / 2, -img.height() / 2, SAMP, skia.Paint(Alphaf=0.8))
            c.restore()

    def draw_end(s, c, st, tt):
        sim = s.sim; wi = sim.winner
        S, F, A = s.cam
        wx, wy = st['pos'][wi]
        sx, sy = (wx - F[0]) * S + A[0], (wy - F[1]) * S + A[1]
        e = ease_io(tt / 0.6)
        tx, ty = 540, 790
        x, y = sx + (tx - sx) * e, sy + (ty - sy) * e
        r0 = sim.r * S; r1 = 132
        rr = r0 + (r1 - r0) * e
        draw_bubble(c, s.fl.img(s.lab[wi][0], r1), x, y, r1, scale=rr / r1)
        a1 = ease_out((tt - 0.35) / 0.35)
        if a1 > 0:
            dy = 18 * (1 - a1)
            txt(c, 'WINNER', 540, 1000 + dy, 25, GREY, tf=TF_S, align='c', alpha=a1, spacing=0.18)
            txt(c, s.lab[wi][1], 540, 1088 + dy, 84, INK, tf=TFD_B, align='c', alpha=a1)
        rows = [(2, s.byplace.get(2)), (3, s.byplace.get(3))]
        for k, (pl, i) in enumerate(rows):
            if i is None: continue
            a2 = ease_out((tt - 0.6 - 0.12 * k) / 0.3)
            if a2 <= 0: continue
            y0 = 1170 + k * 74 + 14 * (1 - a2)
            c.drawLine(300, y0 - 44, 780, y0 - 44, skia.Paint(Color=col(LIGHT, 255 * a2), StrokeWidth=2, AntiAlias=True))
            txt(c, str(pl), 316, y0, 34, GREY, tf=TFD_S, alpha=a2)
            img = s.fl.img(s.lab[i][0], 18)
            c.drawImage(img, 370 - img.width() / 2, y0 - 12 - img.height() / 2, SAMP, skia.Paint(Alphaf=a2))
            txt(c, s.lab[i][1], 404, y0, 34, INK, tf=TF_M, alpha=a2)
        a3 = ease_out((tt - 0.95) / 0.3)
        if a3 > 0:
            txt(c, 'Which country should join next round?', 540, 1360, 32, GREY, tf=TF_M, align='c', alpha=a3)


# ── sound: bubble pops only
def bubble_pop(rng, f0, gain=1.0, big=False):
    dur = 0.16 if big else 0.075
    n = int(SR * dur); t = np.arange(n) / SR
    f = f0 * (0.72 + 1.15 * np.exp(-t / (0.011 if not big else 0.02)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.minimum(1, t * 2500) * np.exp(-t / (0.02 if not big else 0.05))
    body = np.sin(ph) * env
    click = np.zeros(n); k = int(SR * 0.0025)
    nz = np.array([rng.uniform(-1, 1) for _ in range(k)])
    nz = np.diff(np.concatenate([[0], nz]))     # crude high-pass
    for j in range(1, k): nz[j] = 0.55 * nz[j] + 0.45 * nz[j - 1]   # then a gentle low-pass
    click[:k] = nz * np.linspace(1, 0, k)
    low = np.sin(2 * np.pi * (f0 * 0.22) * t) * np.exp(-t * (40 if not big else 16)) * np.minimum(1, t * 1500)
    sig = 0.75 * body + 0.55 * click + (0.35 if big else 0.18) * low
    if big:   # a few tiny droplets after the burst
        for j in range(4):
            off = int(SR * rng.uniform(0.02, 0.09)); m = int(SR * 0.012); tt = np.arange(m) / SR
            fj = rng.uniform(2200, 3600)
            d = np.sin(2 * np.pi * fj * tt) * np.exp(-tt * 260) * 0.12
            sig[off:off + m] += d[:max(0, min(m, n - off))]
    return (sig * gain).astype(np.float32)


def build_audio(rd, path):
    rng = random.Random(11)
    total = rd.total
    buf = np.zeros(int(SR * (total + 1.0)), np.float32)
    def add(sig, t):
        i = int(t * SR)
        if 0 <= i < len(buf):
            j = min(len(buf), i + len(sig)); buf[i:j] += sig[:j - i]
    for et, kind, d in rd.sim.events:
        if kind != 'out': continue
        final = d['left'] == 1
        prog = 1 - d['left'] / max(1, rd.sim.n - 1)
        f0 = (640 + 520 * prog) * rng.uniform(0.94, 1.06) if not final else 520
        add(bubble_pop(rng, f0, rng.uniform(0.8, 1.0), big=final), rd.out_time(et))
    te = (rd.nsim + rd.nhold) * DT
    add(bubble_pop(rng, 420, 0.75, big=True), te + 0.55)          # winner bubble lands
    add(bubble_pop(rng, 1500, 0.35), te + 0.62); add(bubble_pop(rng, 1650, 0.32), te + 0.74)   # standings rows
    buf = buf[:int(SR * total)]
    nx = int(SR * XFADE); ramp = np.linspace(0, 1, nx, dtype=np.float32)
    buf[-nx:] = buf[-nx:] * (1 - ramp) + buf[:nx] * ramp
    buf = np.tanh(buf * 2.0) / np.tanh(2.0)
    buf = buf / (np.abs(buf).max() + 1e-6) * 0.80
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((buf * 32767).astype(np.int16).tobytes())


def pick_sim(seed0, tries):
    best = None
    for k in range(tries):
        try:
            sim = finalize(gen.make_sim('spikes', seed0 + k * 977, OPTS, DUR))
        except RuntimeError:
            continue
        dur = len(sim.frames) * DT
        outs = sorted(et for et, kd, d in sim.events if kd == 'out')
        first = outs[0] if outs else 9
        gaps = np.diff([0] + outs) if outs else [9]
        duel = dur - next((et for et, kd, d in sim.events if kd == 'out' and d['left'] == 2), dur)
        score = -2.0 * max(0, first - 0.8) - 1.2 * max(0, max(gaps) - 1.6) + min(duel, 2.4) - 0.3 * abs(dur - 14.5)
        if best is None or score > best[0]: best = (score, seed0 + k * 977, sim)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--seed', type=int, default=4242); ap.add_argument('--tries', type=int, default=30)
    ap.add_argument('--preview', action='store_true')
    a = ap.parse_args()
    score, seed, sim = pick_sim(a.seed, a.tries)
    labels = COUNTRIES[:]; random.Random(seed).shuffle(labels)   # shuffled independently of the outcome
    labels = labels[:sim.n]
    rd = Minimal(sim, labels)
    meta = dict(seed=seed, n=sim.n, winner=labels[sim.winner][1], second=labels[rd.byplace[2]][1],
                third=labels[rd.byplace[3]][1], dur=round(rd.total, 2), score=round(score, 2))
    print(json.dumps(meta), flush=True)
    if a.preview:
        picks = {0, 30, 90, 240, 420, 600, rd.nsim - 60, rd.nsim - 1, rd.nsim + rd.nhold + 20, rd.nsim + rd.nhold + 70, rd.ntot - 30, rd.ntot - 1}
        for fi in range(rd.ntot):
            arr = rd.frame(fi)
            if fi in picks: skia.Image.fromarray(arr, colorType=skia.kRGBA_8888_ColorType).save(f"{a.out}_{fi:04d}.png")
        return
    wav = a.out + '.wav'
    build_audio(rd, wav)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
           '-i', wav, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p', '-profile:v', 'high',
           '-g', '120', '-r', str(FPS), '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', '-shortest', a.out]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(rd.ntot): pr.stdin.write(rd.frame(fi).tobytes())
    pr.stdin.close(); pr.wait(); os.remove(wav)
    json.dump(meta, open(a.out + '.json', 'w'))
    print('DONE', a.out, flush=True)


if __name__ == '__main__':
    main()
