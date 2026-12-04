#!/usr/bin/env python3
"""Last Flag Standing — Shorts generator v2.
Simulate first (with a pacing director), then render 1080x1920 @60fps + synthesized audio.
usage: gen.py MODE SEED OUT.mp4 [--preview]
"""
import sys, os, math, random, json, subprocess, wave
import numpy as np
import skia

W, H, FPS, SUB = 1080, 1920, 60, 4
DT = 1.0 / FPS
CX, CY, R0 = 500.0, 1030.0, 340.0   # arena kept inside YouTube Shorts safe zone
HERE = os.path.dirname(os.path.abspath(__file__))
FLAGDIR = os.path.join(HERE, 'package', 'flags', '1x1')
FB = '/usr/share/fonts/opentype/inter/Inter-Black.otf'
FX = '/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf'
TF_B = skia.Typeface.MakeFromFile(FB)
TF_X = skia.Typeface.MakeFromFile(FX)

COUNTRIES = [
 ('us','USA'),('in','India'),('br','Brazil'),('id','Indonesia'),('ph','Philippines'),('mx','Mexico'),
 ('gb','UK'),('de','Germany'),('fr','France'),('it','Italy'),('es','Spain'),('pt','Portugal'),
 ('nl','Netherlands'),('be','Belgium'),('pl','Poland'),('lt','Lithuania'),('lv','Latvia'),('ee','Estonia'),
 ('ua','Ukraine'),('ro','Romania'),('gr','Greece'),('tr','Turkey'),('se','Sweden'),('no','Norway'),
 ('fi','Finland'),('dk','Denmark'),('ie','Ireland'),('ch','Switzerland'),('at','Austria'),('cz','Czechia'),
 ('hu','Hungary'),('rs','Serbia'),('hr','Croatia'),('ca','Canada'),('ar','Argentina'),('co','Colombia'),
 ('cl','Chile'),('pe','Peru'),('jp','Japan'),('kr','South Korea'),('cn','China'),('vn','Vietnam'),
 ('th','Thailand'),('my','Malaysia'),('pk','Pakistan'),('bd','Bangladesh'),('sa','Saudi Arabia'),
 ('ae','UAE'),('eg','Egypt'),('ma','Morocco'),('ng','Nigeria'),('za','South Africa'),('ke','Kenya'),
 ('au','Australia'),('nz','New Zealand'),('il','Israel'),('ir','Iran'),('jm','Jamaica'),('qa','Qatar'),
 ('dz','Algeria'),('gh','Ghana'),('ve','Venezuela'),('cu','Cuba'),('sg','Singapore'),('kz','Kazakhstan'),
]

THEMES = {
 'ring':   dict(bg1=(10,14,32), bg2=(26,10,48), ring=(120,255,120), ring2=(190,90,255), acc=(255,215,0)),
 'race':   dict(bg1=(6,18,30), bg2=(10,40,60), ring=(80,220,255), ring2=(255,90,200), acc=(255,215,0)),
 'spikes': dict(bg1=(24,8,14), bg2=(40,12,30), ring=(240,240,255), ring2=(255,60,70), acc=(255,215,0)),
 'hole':   dict(bg1=(8,6,20), bg2=(30,8,50), ring=(160,120,255), ring2=(255,140,40), acc=(255,215,0)),
}
TITLES = {
 'ring':   ('LAST COUNTRY', 'INSIDE WINS'),
 'race':   ('FIRST COUNTRY', 'OUT WINS'),
 'spikes': ('DON\'T TOUCH', 'THE SPIKES'),
 'hole':   ('SURVIVE THE', 'BLACK HOLE'),
}

def C(rgb, a=255):
    return skia.Color(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(a))

# ───────────────────────────── simulation ─────────────────────────────
class Sim:
    def __init__(s, mode, seed, opts=None):
        o = opts or {}
        s.mode, s.rng = mode, random.Random(seed)
        rng = s.rng
        if mode == 'race':
            n = rng.randint(10, 13)
        elif mode == 'hole':
            n = rng.randint(*o.get('n_hole', (16, 22)))
        else:
            n = rng.randint(*o.get('n', (18, 26)))
        picks = rng.sample(COUNTRIES, n)
        if not any(c[0] == 'lt' for c in picks) and rng.random() < 0.35:
            picks[0] = ('lt', 'Lithuania')
        s.codes = [p[0] for p in picks]; s.names = [p[1] for p in picks]
        s.n = n
        s.r = 23.0 if mode == 'race' else o.get('r_fn', lambda k: 32.0 if k <= 20 else 29.0)(n)
        s.T = rng.uniform(*o.get('T', (14.5, 17.0)))           # target time of final decisive moment
        s.duel_hold = o.get('duel_hold', 2.2)
        s.speed = rng.uniform(560, 640) if mode != 'race' else rng.uniform(520, 600)
        s.alive = np.ones(n, bool)
        s.R = R0
        s.t = 0.0
        s.events = []        # (t, kind, data)
        s.frames = []
        s.p = 0.7 if mode != 'race' else 0.5
        s.spin = rng.choice([-1, 1]) * rng.uniform(1.0, 1.4)
        s.gap_ang = rng.uniform(0, 2 * math.pi)
        s.boost = 1.0
        s.twist_done = False
        s.winner = None
        s.dead_t = np.full(n, -1.0)
        s.exit_v = np.zeros((n, 2))
        # spawn
        if mode == 'race':
            s.rings = [dict(r=r, alive=True, ang=rng.uniform(0, 6.28), spin=(1 if k % 2 == 0 else -1) * rng.uniform(1.1, 1.7))
                       for k, r in enumerate(np.linspace(150, R0, 6))]
            spawn_r = 150 - s.r - 6
        else:
            spawn_r = s.R - s.r - 12
        pos = []
        while len(pos) < n:
            a = rng.uniform(0, 2 * math.pi); d = math.sqrt(rng.random()) * spawn_r
            if mode == 'hole' and d < 140: continue
            p = (CX + d * math.cos(a), CY + d * math.sin(a))
            if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > (2.15 * s.r) ** 2 for q in pos):
                pos.append(p)
        s.pos = np.array(pos, float)
        ang = np.array([rng.uniform(0, 2 * math.pi) for _ in range(n)])
        s.vel = np.stack([np.cos(ang), np.sin(ang)], 1) * s.speed
        if mode == 'hole':   # tangential orbits
            d = s.pos - [CX, CY]; tang = np.stack([-d[:, 1], d[:, 0]], 1)
            tang /= np.linalg.norm(tang, axis=1, keepdims=True)
            s.vel = (tang * 0.85 + s.vel / s.speed * 0.35) * s.speed * 0.8
            s.hole = 40.0
        if mode == 'spikes':
            s.arcs = rng.randint(3, 4)
            s.cov = 0.2
        s.hw = 0.35
        s.last_bounce = -1
        s.last_hit = -1

    # target curve of alive countries over time (fast early drops = hook)
    def target(s, t):
        u = min(1.0, t / s.T)
        return 1 + (s.n - 1) * (1 - u) ** 1.35

    def ev(s, kind, **d):
        s.events.append((s.t, kind, d))

    def director(s):
        na = int(s.alive.sum())
        if s.mode == 'race':
            k = sum(1 for r in s.rings if r['alive'])
            tgt = 6 * (1 - min(1, s.t / s.T)) ** 1.05
            err = k - tgt
        else:
            err = na - s.target(s.t)
        want = 0.45 + 0.22 * err
        if s.mode != 'race' and na == 2:
            # final duel: hold tension ~2.2s, then release
            if not hasattr(s, 'duel_t'): s.duel_t = s.t
            want = 0.02 if s.t - s.duel_t < s.duel_hold else 0.25 + (s.t - s.duel_t - s.duel_hold) * 0.6
        if s.mode == 'race' and k == 1:
            if not hasattr(s, 'duel_t'): s.duel_t = s.t
            want = 0.2 if s.t - s.duel_t < 1.2 else 1.0
        if s.mode != 'race' and na == s.n: want = 0.9   # instant hook: push until first elimination   # instant hook: first elimination in <1s
        want = max(0.02, min(1.0, want))
        s.p += (want - s.p) * 0.04

    def step(s):
        dt = DT / SUB
        s.director()
        m = s.mode
        # twist at ~48%: speed boost (re-engagement beat)
        if not s.twist_done and s.t > s.T * 0.48:
            s.twist_done = True; s.boost = 1.22; s.spin *= -1.35
            s.ev('twist', text=('SPEED UP!' if m != 'hole' else 'GRAVITY x2!'))
        if m == 'ring': s.hw = 0.10 + 0.62 * s.p
        if m == 'spikes':
            s.cov = 0.05 + 0.5 * s.p
            s.R = R0 - 50 * min(1, s.t / (s.T + 2))
        if m == 'hole': s.hole = 28 + 95 * s.p
        if m == 'race':
            for rg in s.rings: rg['ang'] += rg['spin'] * DT * s.boost
            s.hw = 0.10 + 0.42 * s.p
        s.gap_ang += s.spin * DT
        for _ in range(SUB):
            s.substep(dt)
            if s.winner is not None: break
        s.t += DT

    def inner_ring(s):
        for k, rg in enumerate(s.rings):
            if rg['alive']: return k, rg
        return None, None

    def substep(s, dt):
        m, r = s.mode, s.r
        al = np.where(s.alive)[0]
        # gravity (black hole)
        if m == 'hole':
            d = np.array([CX, CY]) - s.pos[al]; dist = np.linalg.norm(d, axis=1, keepdims=True) + 1e-6
            g = (5.5e6 * (0.5 + 1.6 * s.p) * s.boost) / (dist ** 1.35 + 4000)
            s.vel[al] += d / dist * g * dt
            nrm = d / dist; vr = (s.vel[al] * nrm).sum(1, keepdims=True); vt = s.vel[al] - vr * nrm
            s.vel[al] -= vt * (1.6 * s.p * s.p) * dt   # orbit decay -> spiral in when behind schedule
        s.pos[al] += s.vel[al] * dt
        # ball-ball
        if len(al) > 1:
            P = s.pos[al]; D = P[:, None, :] - P[None, :, :]
            dist2 = (D ** 2).sum(-1); np.fill_diagonal(dist2, 1e9)
            ii, jj = np.where(dist2 < (2 * r) ** 2)
            for a, b in zip(ii, jj):
                if a >= b: continue
                A, B = al[a], al[b]
                dv = s.pos[A] - s.pos[B]; dd = math.hypot(*dv) + 1e-6; nrm = dv / dd
                ov = 2 * r - dd
                s.pos[A] += nrm * ov / 2; s.pos[B] -= nrm * ov / 2
                rel = np.dot(s.vel[A] - s.vel[B], nrm)
                if rel < 0:
                    s.vel[A] -= rel * nrm; s.vel[B] += rel * nrm
                    if s.t - s.last_hit > 0.05:
                        s.last_hit = s.t; s.ev('hit', x=float(s.pos[A][0]))
        # walls
        for i in al:
            dx, dy = s.pos[i][0] - CX, s.pos[i][1] - CY
            d = math.hypot(dx, dy) + 1e-6
            nx, ny = dx / d, dy / d
            if m == 'hole' and d < s.hole + r * 0.35:
                s.kill(i, 'swallow'); continue
            if m == 'race':
                k, rg = s.inner_ring()
                Rk = rg['r']
                if d + r > Rk - 5:
                    if s.in_gap(math.atan2(dy, dx), rg['ang'], s.hw, r / Rk):
                        if d - r > Rk + 6:
                            rg['alive'] = False
                            s.ev('shatter', k=k, who=int(i), r=Rk)
                            if all(not q['alive'] for q in s.rings):
                                s.winner = int(i); s.ev('win', who=int(i)); return
                        continue
                    s.bounce(i, nx, ny, d, Rk - 5); continue
                continue
            if m == 'ring':
                if d + r > s.R - 7:
                    if s.in_gap(math.atan2(dy, dx), s.gap_ang, s.hw, r / s.R) or d - r > s.R - 20:
                        if d - r > s.R + 8:
                            s.kill(i, 'escape')
                        continue
                    s.bounce(i, nx, ny, d, s.R - 7)
                continue
            if d + r > s.R - 7:
                if m == 'spikes' and s.in_spike(math.atan2(dy, dx)):
                    s.kill(i, 'spike'); continue
                s.bounce(i, nx, ny, d, s.R - 7)
        # constant energy (non-hole) / clamp (hole)
        al = np.where(s.alive)[0]
        sp = np.linalg.norm(s.vel[al], axis=1, keepdims=True) + 1e-6
        if m == 'hole':
            tgt = np.clip(sp, 380 * s.boost, 1000 * s.boost)
        else:
            tgt = s.speed * s.boost
        s.vel[al] = s.vel[al] / sp * tgt
        na = int(s.alive.sum())
        if m != 'race' and na == 1 and s.winner is None:
            s.winner = int(al[0]); s.ev('win', who=s.winner)

    def in_gap(s, a, center, hw, margin):
        da = (a - center + math.pi) % (2 * math.pi) - math.pi
        return abs(da) < hw - margin * 0.9

    def in_spike(s, a):
        for k in range(s.arcs):
            c = s.gap_ang + k * 2 * math.pi / s.arcs
            da = (a - c + math.pi) % (2 * math.pi) - math.pi
            if abs(da) < s.cov * math.pi / s.arcs: return True
        return False

    def bounce(s, i, nx, ny, d, lim):
        v = s.vel[i]; vn = v[0] * nx + v[1] * ny
        if vn > 0:
            s.vel[i] = v - 2 * vn * np.array([nx, ny])
            if s.t - s.last_bounce > 0.075:
                s.last_bounce = s.t; s.ev('bounce', who=int(i))
        s.pos[i] = [CX + nx * (lim - s.r), CY + ny * (lim - s.r)]

    def kill(s, i, how):
        s.alive[i] = False; s.dead_t[i] = s.t; s.exit_v[i] = s.vel[i]
        s.ev('out', who=int(i), how=how, x=float(s.pos[i][0]), y=float(s.pos[i][1]), left=int(s.alive.sum()))

    def run(s):
        while s.winner is None and s.t < 40:
            st = dict(pos=s.pos.copy(), alive=s.alive.copy(), gap=s.gap_ang, hw=s.hw, R=s.R, t=s.t,
                      hole=getattr(s, 'hole', 0), cov=getattr(s, 'cov', 0))
            if s.mode == 'race': st['rings'] = [(q['r'], q['alive'], q['ang']) for q in s.rings]
            s.frames.append(st)
            s.step()
        return s.winner is not None

# ───────────────────────────── rendering ─────────────────────────────
class Art:
    def __init__(s, sim):
        s.sim = sim; s.th = THEMES[sim.mode]
        s.cache = {}
        s.bg = s.make_bg()

    def flag(s, code, r):
        key = (code, int(r))
        if key in s.cache: return s.cache[key]
        sz = int(r * 2 + 4)
        surf = skia.Surface(sz, sz); c = surf.getCanvas(); c.clear(skia.ColorTRANSPARENT)
        dom = skia.SVGDOM.MakeFromStream(skia.Stream.MakeFromFile(os.path.join(FLAGDIR, code + '.svg')))
        c.save(); path = skia.Path(); path.addCircle(sz / 2, sz / 2, r); c.clipPath(path, doAntiAlias=True)
        c.translate(sz / 2 - r, sz / 2 - r); dom.setContainerSize(skia.Size(2 * r, 2 * r)); dom.render(c)
        c.restore()
        # glossy shading
        sh = skia.GradientShader.MakeRadial(skia.Point(sz / 2 - r * 0.35, sz / 2 - r * 0.45), r * 1.5,
                                            [skia.Color(255, 255, 255, 110), skia.Color(255, 255, 255, 0), skia.Color(0, 0, 0, 90)], [0, 0.45, 1])
        c.drawCircle(sz / 2, sz / 2, r, skia.Paint(Shader=sh, AntiAlias=True))
        c.drawCircle(sz / 2, sz / 2, r - 1.2, skia.Paint(Color=skia.Color(255, 255, 255, 200), Style=skia.Paint.kStroke_Style, StrokeWidth=2.4, AntiAlias=True))
        img = surf.makeImageSnapshot(); s.cache[key] = img
        return img

    def make_bg(s):
        surf = skia.Surface(W, H); c = surf.getCanvas()
        sh = skia.GradientShader.MakeLinear([skia.Point(0, 0), skia.Point(0, H)], [C(s.th['bg1']), C(s.th['bg2']), C(s.th['bg1'])], [0, 0.55, 1])
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Shader=sh))
        g = skia.Paint(Color=skia.Color(255, 255, 255, 10), StrokeWidth=2)
        for x in range(0, W, 60): c.drawLine(x, 0, x, H, g)
        for y in range(0, H, 60): c.drawLine(0, y, W, y, g)
        glow = skia.GradientShader.MakeRadial(skia.Point(CX, CY), 650, [C(s.th['ring'], 40), C(s.th['ring'], 0)], [0, 1])
        c.drawCircle(CX, CY, 650, skia.Paint(Shader=glow))
        vig = skia.GradientShader.MakeRadial(skia.Point(W / 2, H / 2), 1250, [skia.Color(0, 0, 0, 0), skia.Color(0, 0, 0, 150)], [0.55, 1])
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Shader=vig))
        return surf.makeImageSnapshot()

def text(c, s, x, y, size, color, tf=TF_B, align='c', shadow=True, stroke=0, scale=1.0):
    f = skia.Font(tf, size * scale)
    w = f.measureText(s)
    if align == 'c': x -= w / 2
    elif align == 'r': x -= w
    if shadow:
        c.drawString(s, x + 4, y + 6, f, skia.Paint(Color=skia.Color(0, 0, 0, 150), AntiAlias=True,
                     MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 6)))
    if stroke:
        c.drawString(s, x, y, f, skia.Paint(Color=skia.Color(0, 0, 0, 230), Style=skia.Paint.kStroke_Style, StrokeWidth=stroke, AntiAlias=True, StrokeJoin=skia.Paint.kRound_Join))
    c.drawString(s, x, y, f, skia.Paint(Color=color, AntiAlias=True))
    return w

def ease_out(u): u = max(0, min(1, u)); return 1 - (1 - u) ** 3
def ease_back(u):
    u = max(0, min(1, u)); c1 = 1.9; return 1 + (c1 + 1) * (u - 1) ** 3 + c1 * (u - 1) ** 2

class Renderer:
    WIN_LEN = 1.75   # short winner card -> loop-friendly, no dead air

    def __init__(s, sim):
        s.sim = sim; s.art = Art(sim); s.th = s.art.th
        s.particles = []
        s.rng = random.Random(7)
        s.toasts = []    # (t, idx, text)
        s.shake = 0
        s.count_pulse = -9
        s.banner = None
        s.trails = {i: [] for i in range(sim.n)}
        s.evq = sorted(sim.events, key=lambda e: e[0])
        s.ei = 0
        s.surf = skia.Surface(W, H)
        s.ring_flash = 0
        s.shards = []

    def burst(s, x, y, col, n=26, spd=520):
        for _ in range(n):
            a = s.rng.uniform(0, 6.283); v = s.rng.uniform(0.3, 1) * spd
            s.particles.append([x, y, math.cos(a) * v, math.sin(a) * v, s.rng.uniform(0.5, 0.95), col, s.rng.uniform(4, 9)])

    def frame(s, fi):
        sim = s.sim
        nsim = len(sim.frames)
        t = fi * DT
        c = s.surf.getCanvas()
        c.drawImage(s.art.bg, 0, 0)
        if fi < nsim:
            st = sim.frames[fi]
        else:
            st = sim.frames[-1]
        # process events up to t
        while s.ei < len(s.evq) and s.evq[s.ei][0] <= t:
            et, kind, d = s.evq[s.ei]; s.ei += 1
            if kind == 'out':
                i = d['who']; col = (255, 80, 90) if d['how'] != 'escape' else (255, 230, 120)
                s.burst(d['x'], d['y'], col, 30 if d['how'] != 'swallow' else 14)
                verb = {'escape': 'ESCAPED', 'spike': 'SPIKED', 'swallow': 'SWALLOWED'}[d['how']]
                s.toasts.append((et, i, f"{sim.names[i].upper()} {verb}"))
                s.count_pulse = et; s.shake = max(s.shake, 7)
                if d['left'] == 2:
                    al = [j for j in range(sim.n) if sim.alive_at(fi, j)] if False else None
            elif kind == 'shatter':
                rr = d['r']
                for k in range(40):
                    a = s.rng.uniform(0, 6.283)
                    s.shards.append([CX + math.cos(a) * rr, CY + math.sin(a) * rr, math.cos(a) * s.rng.uniform(150, 600), math.sin(a) * s.rng.uniform(150, 600), 0.9, s.rng.uniform(0, 6.28), s.rng.uniform(-9, 9)])
                s.toasts.append((et, d['who'], f"{sim.names[d['who']].upper()} BROKE RING {d['k'] + 1}"))
                s.count_pulse = et; s.shake = max(s.shake, 10); s.ring_flash = et
            elif kind == 'twist':
                s.banner = (et, d['text'])
        # shake
        sx = sy = 0
        if s.shake > 0.3:
            sx = s.rng.uniform(-1, 1) * s.shake; sy = s.rng.uniform(-1, 1) * s.shake; s.shake *= 0.82
        c.save(); c.translate(sx, sy)
        s.draw_arena(c, st, t)
        s.draw_balls(c, st, fi, t)
        s.draw_fx(c)
        c.restore()
        s.draw_hud(c, st, fi, t)
        if fi >= nsim:
            s.draw_winner(c, t - nsim * DT)
        img = s.surf.makeImageSnapshot()
        return img.toarray(colorType=skia.kRGBA_8888_ColorType)

    def draw_arena(s, c, st, t):
        sim, th = s.sim, s.th
        m = sim.mode
        glowp = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap,
                           MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14))
        solid = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)

        def arc(R, a0, sweep, col, w=14, alpha=255):
            rect = skia.Rect(CX - R, CY - R, CX + R, CY + R)
            glowp.setColor(C(col, int(alpha * 0.75))); glowp.setStrokeWidth(w + 10)
            c.drawArc(rect, math.degrees(a0), math.degrees(sweep), False, glowp)
            solid.setColor(C(col, alpha)); solid.setStrokeWidth(w)
            c.drawArc(rect, math.degrees(a0), math.degrees(sweep), False, solid)
        prog = min(1, st['t'] / sim.T)
        mix = lambda a, b, u: tuple(a[k] + (b[k] - a[k]) * u for k in range(3))
        if m == 'ring':
            col = mix(th['ring'], th['ring2'], prog)
            hw = st['hw']
            arc(st['R'], st['gap'] + hw, 2 * math.pi - 2 * hw, col)
            for e in (st['gap'] - hw, st['gap'] + hw):   # gap edge markers
                c.drawCircle(CX + math.cos(e) * st['R'], CY + math.sin(e) * st['R'], 11, skia.Paint(Color=skia.ColorWHITE, AntiAlias=True))
        elif m == 'race':
            fl = max(0, 1 - (t - s.ring_flash) / 0.25)
            for k, (rr, alive, ang) in enumerate(st['rings']):
                if not alive: continue
                u = k / 5
                col = mix(th['ring'], th['ring2'], u)
                hw = sim.hw if True else 0.3
                arc(rr, ang + hw, 2 * math.pi - 2 * hw, col, w=10, alpha=255)
        elif m == 'spikes':
            R = st['R']; cov = st['cov']
            arc(R, 0, 2 * math.pi, th['ring'], w=12)
            for k in range(sim.arcs):
                cen = st['gap'] + k * 2 * math.pi / sim.arcs
                half = cov * math.pi / sim.arcs
                arc(R, cen - half, 2 * half, th['ring2'], w=16)
                nsp = max(2, int(half * R / 26))
                path = skia.Path()
                for j in range(nsp):
                    a = cen - half + (j + 0.5) * 2 * half / nsp
                    bw = half / nsp * 0.9
                    p1 = (CX + math.cos(a - bw) * R, CY + math.sin(a - bw) * R)
                    p2 = (CX + math.cos(a + bw) * R, CY + math.sin(a + bw) * R)
                    tip = (CX + math.cos(a) * (R - 46), CY + math.sin(a) * (R - 46))
                    path.moveTo(*p1); path.lineTo(*tip); path.lineTo(*p2); path.close()
                c.drawPath(path, skia.Paint(Color=C(th['ring2']), AntiAlias=True))
        elif m == 'hole':
            arc(st['R'], 0, 2 * math.pi, th['ring'], w=12)
            h = st['hole']
            # accretion disk
            for k in range(3):
                rr = h * (1.5 + k * 0.45)
                sh = skia.GradientShader.MakeSweep(CX, CY, [C(th['ring2'], 0), C(th['ring2'], 170 - k * 45), C(th['ring2'], 0)], None,
                                                   skia.TileMode.kClamp, 0, 360, 0, skia.Matrix.RotateDeg((t * (260 - k * 60)) % 360, skia.Point(CX, CY)))
                c.drawCircle(CX, CY, rr, skia.Paint(Shader=sh, Style=skia.Paint.kStroke_Style, StrokeWidth=10 + k * 4, AntiAlias=True))
            gl = skia.GradientShader.MakeRadial(skia.Point(CX, CY), h * 2.2, [C(th['ring2'], 120), C(th['ring2'], 0)], [0.4, 1])
            c.drawCircle(CX, CY, h * 2.2, skia.Paint(Shader=gl))
            c.drawCircle(CX, CY, h, skia.Paint(Color=skia.ColorBLACK, AntiAlias=True))
            c.drawCircle(CX, CY, h, skia.Paint(Color=C(th['ring2'], 230), Style=skia.Paint.kStroke_Style, StrokeWidth=4, AntiAlias=True))

    def draw_balls(s, c, st, fi, t):
        sim = s.sim; r = sim.r
        pos, alive = st['pos'], st['alive']
        for i in range(sim.n):
            tr = s.trails[i]
            if alive[i]:
                tr.append((pos[i][0], pos[i][1]))
                if len(tr) > 9: tr.pop(0)
                if len(tr) > 1:
                    p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap)
                    for k in range(1, len(tr)):
                        u = k / len(tr)
                        p.setColor(skia.Color(255, 255, 255, int(70 * u))); p.setStrokeWidth(r * 1.4 * u)
                        c.drawLine(tr[k - 1][0], tr[k - 1][1], tr[k][0], tr[k][1], p)
                img = s.art.flag(sim.codes[i], r)
                c.drawImage(img, pos[i][0] - img.width() / 2, pos[i][1] - img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
            elif sim.dead_t[i] >= 0 and t - sim.dead_t[i] < 0.55 and sim.mode != 'race':
                # departing animation
                u = (t - sim.dead_t[i]) / 0.55
                if sim.mode == 'hole':
                    x = CX + (tr[-1][0] - CX) * (1 - u); y = CY + (tr[-1][1] - CY) * (1 - u); rr = r * (1 - u)
                elif sim.mode == 'ring':
                    v = sim.exit_v[i]; x = tr[-1][0] + v[0] * (t - sim.dead_t[i]); y = tr[-1][1] + v[1] * (t - sim.dead_t[i]); rr = r * (1 - 0.3 * u)
                else:
                    x, y = tr[-1]; rr = r * (1 + 0.8 * u)
                if rr > 2:
                    img = s.art.flag(sim.codes[i], r)
                    pa = skia.Paint(Alphaf=max(0, 1 - u))
                    c.save(); c.translate(x, y); c.scale(rr / r, rr / r)
                    c.drawImage(img, -img.width() / 2, -img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear), pa); c.restore()

    def draw_fx(s, c):
        keep = []
        p = skia.Paint(AntiAlias=True)
        for q in s.particles:
            q[0] += q[2] * DT; q[1] += q[3] * DT; q[2] *= 0.95; q[3] *= 0.95; q[4] -= DT
            if q[4] > 0:
                p.setColor(C(q[5], int(255 * min(1, q[4] * 2)))); c.drawCircle(q[0], q[1], q[6] * min(1, q[4] * 2), p); keep.append(q)
        s.particles = keep
        keep = []
        p.setColor(C(s.th['ring'])); p.setStyle(skia.Paint.kFill_Style)
        for q in s.shards:
            q[0] += q[2] * DT; q[1] += q[3] * DT; q[3] += 900 * DT; q[4] -= DT; q[5] += q[6] * DT
            if q[4] > 0:
                p.setAlphaf(min(1, q[4] * 1.5))
                c.save(); c.translate(q[0], q[1]); c.rotate(math.degrees(q[5])); c.drawRect(skia.Rect(-11, -4, 11, 4), p); c.restore(); keep.append(q)
        s.shards = keep

    def draw_hud(s, c, st, fi, t):
        sim = s.sim
        l1, l2 = TITLES[sim.mode]
        text(c, l1, W / 2, 300, 92, skia.ColorWHITE, stroke=10)
        text(c, l2, W / 2, 398, 92, C(s.th['acc']), stroke=10)
        # counter
        if sim.mode == 'race':
            n = sum(1 for q in st['rings'] if q[1]); lab = 'RINGS LEFT'
        else:
            n = int(st['alive'].sum()); lab = 'LEFT'
        if fi >= len(sim.frames): n = 0 if sim.mode == 'race' else 1
        u = (t - s.count_pulse)
        sc = 1 + 0.35 * max(0, 1 - u / 0.25)
        col = skia.Color(255, 60, 120) if u < 0.25 else skia.ColorWHITE
        if sim.mode != 'race' and n <= 3: col = skia.Color(255, 60, 120)
        text(c, str(n), W / 2, 532, 132, col, stroke=10, scale=sc)
        text(c, lab, W / 2, 578, 36, C((90, 220, 255)), tf=TF_X, shadow=False)
        # toast: latest event, single line, safe zone under counter
        if s.toasts:
            et, i, msg = s.toasts[-1]
            age = t - et
            if age < 1.3 and fi < len(sim.frames):
                a = 1 if age < 1.0 else 1 - (age - 1.0) / 0.3
                pop = ease_back(min(1, age / 0.2))
                img = s.art.flag(sim.codes[i], 22)
                f = skia.Font(TF_X, 40); w = f.measureText(msg) + 58
                x0 = W / 2 - w / 2
                c.save(); c.translate(W / 2, 630); c.scale(pop, pop); c.translate(-W / 2, -630)
                rr = skia.RRect.MakeRectXY(skia.Rect(x0 - 18, 598, x0 + w + 18, 662), 32, 32)
                c.drawRRect(rr, skia.Paint(Color=skia.Color(0, 0, 0, int(150 * a)), AntiAlias=True))
                c.drawImage(img, x0 - 2, 630 - img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear), skia.Paint(Alphaf=a))
                text(c, msg, x0 + 56, 645, 40, skia.Color(255, 255, 255, int(255 * a)), tf=TF_X, align='l', shadow=False)
                c.restore()
        # final duel / last ring callout in the toast slot (top safe zone)
        if fi < len(sim.frames) and ((sim.mode != 'race' and n == 2) or (sim.mode == 'race' and n == 1)):
            fresh = s.toasts and t - s.toasts[-1][0] < 1.0
            if not fresh:
                if sim.mode == 'race':
                    msg = 'LAST RING!'
                else:
                    al = [i for i in range(sim.n) if st['alive'][i]]
                    msg = f"{sim.names[al[0]].upper()} VS {sim.names[al[1]].upper()}"
                sc2 = 1 + 0.05 * math.sin(t * 14)
                f = skia.Font(TF_X, 42); w = f.measureText(msg)
                c.save(); c.translate(W / 2, 630); c.scale(sc2, sc2)
                c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(-w / 2 - 26, -34, w / 2 + 26, 34), 34, 34), skia.Paint(Color=skia.Color(255, 40, 90, 235), AntiAlias=True))
                text(c, msg, 0, 15, 42, skia.ColorWHITE, tf=TF_X, shadow=False)
                c.restore()
        # twist banner
        if s.banner and t - s.banner[0] < 1.3:
            age = t - s.banner[0]
            a = 1 if age < 1.0 else 1 - (age - 1.0) / 0.3
            sl = ease_out(min(1, age / 0.18))
            c.save(); c.translate(W / 2 + (1 - sl) * -900, CY); c.rotate(-6)
            c.drawRect(skia.Rect(-600, -62, 600, 62), skia.Paint(Color=skia.Color(255, 40, 90, int(235 * a))))
            text(c, s.banner[1], 0, 26, 74, skia.Color(255, 255, 255, int(255 * a)), stroke=0)
            c.restore()

    def draw_winner(s, c, tt):
        sim = s.sim; i = sim.winner
        a = ease_out(tt / 0.2)
        c.drawRect(skia.Rect(0, 0, W, H), skia.Paint(Color=skia.Color(0, 0, 0, int(170 * a))))
        cy = 905
        # rays
        c.save(); c.translate(W / 2, cy); c.rotate(tt * 40)
        rp = skia.Paint(Color=skia.Color(255, 215, 0, int(45 * a)), AntiAlias=True)
        for k in range(14):
            c.rotate(360 / 14); path = skia.Path(); path.moveTo(0, 0); path.lineTo(-70, -1100); path.lineTo(70, -1100); path.close(); c.drawPath(path, rp)
        c.restore()
        sc = ease_back(min(1, tt / 0.35))
        R = 175
        img = s.art.flag(sim.codes[i], R)
        c.save(); c.translate(W / 2, cy); c.scale(sc, sc)
        c.drawCircle(0, 0, R + 14, skia.Paint(Color=skia.Color(255, 215, 0), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 22)))
        c.drawCircle(0, 0, R + 9, skia.Paint(Color=skia.Color(255, 215, 0), AntiAlias=True))
        c.drawImage(img, -img.width() / 2, -img.height() / 2, skia.SamplingOptions(skia.FilterMode.kLinear))
        # crown
        cr = skia.Path(); y0 = -R - 18
        cr.moveTo(-95, y0); cr.lineTo(-110, y0 - 95); cr.lineTo(-48, y0 - 45); cr.lineTo(0, y0 - 120); cr.lineTo(48, y0 - 45); cr.lineTo(110, y0 - 95); cr.lineTo(95, y0); cr.close()
        c.drawPath(cr, skia.Paint(Color=skia.Color(255, 200, 30), AntiAlias=True))
        c.drawPath(cr, skia.Paint(Color=skia.Color(150, 90, 0), AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=5))
        c.restore()
        ts = ease_back(min(1, max(0, tt - 0.1) / 0.3))
        text(c, 'WINNER', W / 2, 640, 120, skia.Color(255, 215, 0), stroke=12, scale=ts)
        text(c, sim.names[i].upper(), W / 2, 1195, 104 if len(sim.names[i]) < 10 else 84, skia.ColorWHITE, stroke=12, scale=ts)
        if tt > 0.45:
            text(c, 'COMMENT YOUR COUNTRY', W / 2, 1285, 46, C((90, 220, 255)), tf=TF_X, stroke=7)
        if tt < 0.05:
            for k in range(140):
                x = s.rng.uniform(80, W - 80)
                s.particles.append([x, s.rng.uniform(200, 500), s.rng.uniform(-200, 200), s.rng.uniform(100, 600), s.rng.uniform(1.2, 1.9),
                                    s.rng.choice([(255, 215, 0), (255, 60, 120), (90, 220, 255), (255, 255, 255), (120, 255, 120)]), s.rng.uniform(5, 10)])
        s.draw_fx(c)

# ───────────────────────────── audio ─────────────────────────────
SR = 48000
def tone(freq, dur, vol=0.3, decay=12.0, harm=(1, 0.35, 0.12)):
    t = np.arange(int(SR * dur)) / SR
    w = sum(a * np.sin(2 * np.pi * freq * (k + 1) * t) for k, a in enumerate(harm))
    env = np.exp(-t * decay) * np.minimum(1, t * 400)
    return (w * env * vol).astype(np.float32)

def noise(dur, vol, decay, lp=0.5, seed=0):
    rg = np.random.default_rng(seed); n = rg.standard_normal(int(SR * dur))
    out = np.zeros_like(n); acc = 0
    for k in range(len(n)): acc += lp * (n[k] - acc); out[k] = acc
    t = np.arange(len(n)) / SR
    return (out * np.exp(-t * decay) * vol).astype(np.float32)

def build_audio(sim, total, path):
    buf = np.zeros(int(SR * (total + 1)), np.float32)
    def add(sig, t):
        i = int(t * SR); j = min(len(buf), i + len(sig)); buf[i:j] += sig[:j - i]
    # chord progression I-V-vi-IV in C, melody climbs through chord tones
    prog = [[60, 64, 67, 72, 76], [55, 59, 62, 67, 71], [57, 60, 64, 69, 72], [53, 57, 60, 65, 69]]
    order = [0, 2, 1, 3, 4, 2, 3, 1]
    mid = lambda n: 440 * 2 ** ((n - 69) / 12)
    pop = noise(0.18, 0.5, 30, 0.35, 1)
    pop = pop + tone(220, 0.18, 0.35, 25, (1, 0.5)) * np.linspace(1, 0.2, len(pop)).astype(np.float32)
    shat = noise(0.5, 0.45, 9, 0.8, 2) + tone(1568, 0.5, 0.15, 7) + tone(2093, 0.5, 0.1, 8)
    hit = tone(1200, 0.05, 0.08, 70, (1,))
    nb = 0
    for et, kind, d in sim.events:
        if kind == 'bounce':
            ch = prog[(nb // 8) % 4]; note = ch[order[nb % 8]] + 12
            add(tone(mid(note), 0.32, 0.17, 9), et); nb += 1
        elif kind == 'hit':
            add(hit, et)
        elif kind == 'out':
            add(pop, et)
            left = d['left']
            if left <= 3: add(tone(mid(48), 0.4, 0.35, 8, (1, 0.6)), et)
        elif kind == 'shatter':
            add(shat, et); add(tone(mid(72 + d['k'] * 2), 0.5, 0.2, 5), et)
        elif kind == 'twist':
            sw = np.arange(int(SR * 0.5)) / SR
            add((np.sin(2 * np.pi * (300 + 900 * sw / 0.5) * sw) * 0.18 * (1 - sw / 0.5)).astype(np.float32), et)
    # beat: kick + hat, tempo rises with progress
    tend = len(sim.frames) * DT
    t = 0.0; beat = 0
    kick = tone(55, 0.25, 0.55, 14, (1, 0.2)); hat = noise(0.05, 0.12, 90, 0.95, 3)
    while t < tend:
        bpm = 112 + 28 * min(1, t / tend)
        add(kick, t); add(hat, t + 30 / bpm)
        t += 60 / bpm; beat += 1
    # winner fanfare
    for k, n in enumerate([60, 64, 67, 72, 76, 79, 84]):
        add(tone(mid(n), 0.9, 0.2, 3.5), tend + k * 0.055)
    add(noise(1.2, 0.12, 3, 0.9, 4), tend)
    buf = np.tanh(buf * 1.1)
    buf = buf[:int(SR * total)]
    buf = buf / (np.abs(buf).max() + 1e-6) * 0.89
    pcm = (buf * 32767).astype(np.int16)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())

# ───────────────────────────── main ─────────────────────────────
def make_sim(mode, seed, opts=None, dur_rng=None):
    lo, hi = dur_rng or ((12.5 if mode == 'race' else 14.0), 20.5)
    for k in range(40):
        sim = Sim(mode, seed * 100 + k, opts)
        ok = sim.run()
        dur = len(sim.frames) * DT
        if ok and lo <= dur <= hi:
            return sim
    raise RuntimeError('no good sim')

def main():
    mode, seed, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    preview = '--preview' in sys.argv
    sim = make_sim(mode, seed)
    rd = Renderer(sim)
    nsim = len(sim.frames); ntot = nsim + int(Renderer.WIN_LEN * FPS)
    total = ntot / FPS
    meta = dict(mode=mode, seed=seed, n=sim.n, winner=sim.names[sim.winner], dur=round(total, 2),
                names=sim.names)
    if preview:
        picks = [0, 30, int(nsim * 0.3), int(nsim * 0.5), int(nsim * 0.75), nsim - 40, nsim + 20, ntot - 1]
        for fi in range(ntot):
            arr = rd.frame(fi)
            if fi in picks:
                skia.Image.fromarray(arr, colorType=skia.kRGBA_8888_ColorType).save(f"{out}_{fi:04d}.png")
        print(json.dumps(meta)); return
    wav = out + '.wav'
    build_audio(sim, total, wav)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
           '-i', wav, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p', '-profile:v', 'high',
           '-g', '120', '-r', str(FPS), '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', '-shortest', out]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(ntot):
        pr.stdin.write(rd.frame(fi).tobytes())
    pr.stdin.close(); pr.wait()
    os.remove(wav)
    json.dump(meta, open(out + '.json', 'w'))
    print(json.dumps(meta))

if __name__ == '__main__':
    main()
