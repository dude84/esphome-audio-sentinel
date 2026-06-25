#!/usr/bin/env python3
"""Audio Sentinel DSP figure with TRUE per-panel time scales:
   top  = live short window (graph_span 5 min)
   bottom = events long window (graph_span 4 h)
so the same cry is a wide hump live but a thin spike across 4 h. A shaded sliver
on the 4 h panel marks where the 5-min live window sits (5/240 = ~2% of width).
Runs the actual DSP coefficients (matches the C++ component / sentinel.yaml).

Regenerate the committed figure:
    python3 _docs/gen_filtering.py            # writes _docs/filtering.svg
    # then rasterize (qlmanage COVER-scales SVGs -> canvas is square on purpose):
    qlmanage -t -s 2200 -o _docs _docs/filtering.svg
    sips -s format png -c 1240 1240 _docs/filtering.svg.png --out _docs/filtering.png
NOTE: keep DSP coeffs below in sync with audio-sentinel/packages/sentinel.yaml.
"""
import math, os

OUT = os.environ.get("OUT", os.path.join(os.path.dirname(__file__), "filtering.svg"))

# DSP coeffs (sentinel.yaml / __init__.py) — keep in sync with the firmware.
ATTACK=1.0; RELEASE=0.15; FLOOR_ALPHA=0.005; FLOOR_DRIFT=0.001; MARGIN=2.0
EV_U=0.75; HOLD_MS=4000; GLIDE=0.30; ATTACK_DB=0.5; EV_BL=0.03
SQUAWK_TH=-55.0; CRY_TH=-32.0

LIVE_DUR=300.0; LIVE_DT=0.25      # 5 min @ 250 ms
EV_DUR=14400.0; EV_DT=2.0         # 4 h  @ 2 s
LIVE_AT_EV=EV_DUR-LIVE_DUR        # live window = final 5 min of the 4 h

def amb(t): return -64.0 + 1.0*math.sin(t*0.011) + 0.6*math.sin(t*0.047) + 0.5*math.sin(t*0.31) + 0.3*math.sin(t*0.83)
def bump(t,c,h,w): return h*math.exp(-((t-c)**2)/(2*w*w))

# Live raw: a squawk ~90 s and the cry ~210 s within the 5-min window.
def raw_live(t):
    return amb(t) + bump(t,90,15,7) + bump(t,210,34,11)*(1+0.05*math.sin(t*0.9))

# Events raw over 4 h: scattered activity + the SAME cry inside the final 5 min.
EV_BURSTS=[(900,10,40),(1500,16,60),(2100,9,35),(4200,22,80),(5000,13,45),
           (6600,28,70),(7200,12,40),(8100,18,55),(9300,9,30),(10800,24,75),
           (11700,14,50),(12600,8,30),
           (LIVE_AT_EV+210,34,11)]   # the cry, in the live window
def raw_ev(t):
    base=-63.0 + 0.8*math.sin(t*0.0009) + 0.5*math.sin(t*0.006)
    return base + sum(bump(t,c,h,w) for c,h,w in EV_BURSTS)

def run_live():
    n=int(LIVE_DUR/LIVE_DT); env=float('nan'); fl=-60.0
    ts=[];raw=[];sm=[];flo=[];gate=[]
    for i in range(n):
        t=i*LIVE_DT; v=raw_live(t)
        if math.isnan(env): env=v
        env += (ATTACK if v>env else RELEASE)*(v-env); s=env
        fl += FLOOR_ALPHA*(s-fl) if s<=fl+MARGIN else FLOOR_DRIFT
        out = round(s*10)/10 if s>fl+MARGIN else round(fl*2)/2
        ts.append(t);raw.append(v);sm.append(s);flo.append(fl);gate.append(out)
    pub=[sorted(gate[max(0,i-2):i+1])[len(gate[max(0,i-2):i+1])//2] for i in range(len(gate))]
    return ts,raw,sm,flo,pub

def run_events():
    n=int(EV_DUR/EV_DT); u=float('nan');bl=float('nan');s=float('nan');tp=0.0
    env=float('nan'); fl=-60.0
    ts=[];raw=[];flo=[];hold=[]
    for i in range(n):
        t=i*EV_DT; v=raw_ev(t)
        # floor (gated EMA approximated at 2 s cadence)
        if math.isnan(env): env=v
        env += (ATTACK if v>env else RELEASE)*(v-env)
        fl += FLOOR_ALPHA*8*(env-fl) if env<=fl+MARGIN else FLOOR_DRIFT*8
        if math.isnan(u): u=v
        if math.isnan(bl): bl=v
        u += EV_U*(v-u); bl += EV_BL*(v-bl)
        now=t*1000.0
        if math.isnan(s): s=u; tp=now
        if u>=s+ATTACK_DB: s=u; tp=now
        elif now-tp>HOLD_MS: s += GLIDE*(bl-s)
        ts.append(t);raw.append(v);flo.append(fl);hold.append(round(s*10)/10)
    return ts,raw,flo,hold

lts,lraw,lsm,lflo,lgate = run_live()
ets,eraw,eflo,ehold = run_events()

# ---- layout ----
W=1240; CANVAS=1240
ML,MR=72,34
PA_T=64; PH=250; GAP=150; PB_T=PA_T+PH+GAP
DBMIN,DBMAX=-70.0,-20.0
CONTENT_H=PB_T+PH+96

def yv(db,top):
    db=max(DBMIN,min(DBMAX,db)); return top+(DBMAX-db)/(DBMAX-DBMIN)*PH
def xa(t): return ML+(t/LIVE_DUR)*(W-ML-MR)          # live x (0..5min)
def xb(t): return ML+(t/EV_DUR)*(W-ML-MR)            # events x (0..4h)
def P(pts): return " ".join(("M" if i==0 else "L")+f"{x:.1f},{y:.1f}" for i,(x,y) in enumerate(pts))

s=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{CANVAS}" viewBox="0 0 {W} {CANVAS}" font-family="Helvetica, Arial, sans-serif">']
s.append(f'<rect width="{W}" height="{CANVAS}" fill="#ffffff"/>')
voff=(CANVAS-CONTENT_H)/2; s.append(f'<g transform="translate(0,{voff:.0f})">')

def grid(top):
    for db in range(-70,-19,10):
        y=yv(db,top)
        s.append(f'<line x1="{ML}" y1="{y:.1f}" x2="{W-MR}" y2="{y:.1f}" stroke="#ececec"/>')
        s.append(f'<text x="{ML-8}" y="{y+4:.1f}" text-anchor="end" fill="#999" font-size="12">{db}</text>')

# ---------- Panel A: LIVE (5 min) ----------
s.append(f'<text x="{ML}" y="{PA_T-20}" fill="#222" font-size="19" font-weight="bold">Live (short window) — graph_span 5 min · 250 ms/sample</text>')
s.append(f'<rect x="{ML}" y="{PA_T}" width="{W-ML-MR}" height="{PH}" fill="#fafafa" stroke="#ddd"/>')
grid(PA_T)
for th,col,lbl in ((SQUAWK_TH,"#ef8b3f","squawk"),(CRY_TH,"#e8505b","cry")):
    y=yv(th,PA_T); s.append(f'<line x1="{ML}" y1="{y:.1f}" x2="{W-MR}" y2="{y:.1f}" stroke="{col}" stroke-width="1.4" stroke-dasharray="7 5" opacity="0.8"/>')
    s.append(f'<text x="{W-MR-6}" y="{y-5:.1f}" text-anchor="end" fill="{col}" font-size="12" font-weight="bold">{lbl} {th:.0f}</text>')
s.append(f'<path d="{P([(xa(t),yv(v,PA_T)) for t,v in zip(lts,lraw)])}" fill="none" stroke="#c7c7c7" stroke-width="1.2"/>')
s.append(f'<path d="{P([(xa(t),yv(v,PA_T)) for t,v in zip(lts,lsm)])}" fill="none" stroke="#7a86c2" stroke-width="1.5" stroke-dasharray="5 4"/>')
s.append(f'<path d="{P([(xa(t),yv(v,PA_T)) for t,v in zip(lts,lflo)])}" fill="none" stroke="#8a8a8a" stroke-width="2.0"/>')
s.append(f'<path d="{P([(xa(t),yv(v,PA_T)) for t,v in zip(lts,lgate)])}" fill="none" stroke="#2f74d0" stroke-width="2.6"/>')
for mn in range(0,6):
    x=xa(mn*60); s.append(f'<text x="{x:.1f}" y="{PA_T+PH+18}" text-anchor="middle" fill="#999" font-size="12">{mn} min</text>')
# annotate the cry hump
s.append(f'<text x="{xa(210):.1f}" y="{yv(-30,PA_T)-8:.1f}" text-anchor="middle" fill="#2f74d0" font-size="12" font-weight="bold">cry</text>')

# ---------- Panel B: EVENTS (4 h) ----------
s.append(f'<text x="{ML}" y="{PB_T-20}" fill="#222" font-size="19" font-weight="bold">Events (long window) — graph_span 4 h · 2 s/sample · peak-hold</text>')
s.append(f'<rect x="{ML}" y="{PB_T}" width="{W-ML-MR}" height="{PH}" fill="#fafafa" stroke="#ddd"/>')
grid(PB_T)
# faint raw + floor + peak-hold
s.append(f'<path d="{P([(xb(t),yv(v,PB_T)) for t,v in zip(ets,eraw)])}" fill="none" stroke="#dcdcdc" stroke-width="0.8"/>')
s.append(f'<path d="{P([(xb(t),yv(v,PB_T)) for t,v in zip(ets,eflo)])}" fill="none" stroke="#a9a9a9" stroke-width="1.5"/>')
s.append(f'<path d="{P([(xb(t),yv(v,PB_T)) for t,v in zip(ets,ehold)])}" fill="none" stroke="#e8830f" stroke-width="2.2"/>')
for h in range(0,5):
    x=xb(h*3600); s.append(f'<text x="{x:.1f}" y="{PB_T+PH+18}" text-anchor="middle" fill="#999" font-size="12">{h} h</text>')

# ---------- 5-min live-window sliver on the 4 h panel + zoom connectors ----------
bx0=xb(LIVE_AT_EV); bx1=xb(EV_DUR)
s.append(f'<rect x="{bx0:.1f}" y="{PB_T}" width="{max(2.0,bx1-bx0):.1f}" height="{PH}" fill="#2f74d0" fill-opacity="0.10" stroke="#2f74d0" stroke-width="1"/>')
s.append(f'<text x="{bx0-6:.1f}" y="{PB_T+14:.1f}" text-anchor="end" fill="#2f74d0" font-size="12" font-weight="bold">5-min live window ↑</text>')
# connectors from live panel bottom corners to the sliver top corners
for lx,ex in ((ML,bx0),(W-MR,bx1)):
    s.append(f'<line x1="{lx:.1f}" y1="{PA_T+PH:.1f}" x2="{ex:.1f}" y2="{PB_T:.1f}" stroke="#2f74d0" stroke-width="1" stroke-dasharray="4 4" opacity="0.55"/>')
s.append(f'<text x="{(ML+(W-MR))/2:.0f}" y="{PA_T+PH+(GAP/2)+5:.0f}" text-anchor="middle" fill="#2f74d0" font-size="13">↑ the 5-min live window above is this ~2% sliver of the 4-hour view ↓</text>')

# ---------- legend ----------
lg=[("#c7c7c7","raw peak"),("#7a86c2","smoothed envelope"),("#8a8a8a","noise floor"),
    ("#2f74d0","gated live (5-min)"),("#e8830f","peak-hold events (4-h)")]
lx=ML; ly=CONTENT_H-26
s.append('<g font-size="13" fill="#444">')
for col,lbl in lg:
    dash=' stroke-dasharray="5 4"' if "envelope" in lbl else ''
    s.append(f'<line x1="{lx}" y1="{ly-4}" x2="{lx+26}" y2="{ly-4}" stroke="{col}" stroke-width="2.6"{dash}/>')
    s.append(f'<text x="{lx+32}" y="{ly}">{lbl}</text>'); lx+=36+len(lbl)*7.2+20
s.append('</g></g></svg>')
open(OUT,"w").write("\n".join(s)); print("wrote",OUT,"content_h",CONTENT_H)
