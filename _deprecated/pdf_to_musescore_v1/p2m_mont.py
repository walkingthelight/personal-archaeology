# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_mont.py. Not maintained; paths point at the old scratch folders.
"""
Builds a side-by-side image of the page crops for the measure numbers given on the command line (usage: name, then measures; vocal staves only if the name contains 'v') and saves it as `crops/<name>.png`.

Project: pdf → MuseScore
Status: active
Needs: pip: Pillow
"""
import json, sys
from PIL import Image, ImageDraw
geo=json.load(open('omrgeo.json'))
def locate(mn):
    for sh in range(2,10):
        G=geo[str(sh)]; off=G['offset']; tot=sum(len(s['stacks']) for s in G['systems'])
        if off<mn<=off+tot:
            r=mn-off-1
            for si,s in enumerate(G['systems']):
                if r<len(s['stacks']): return sh,si,r
                r-=len(s['stacks'])
def crop(mn,voc_only=False):
    sh,si,k=locate(mn); s=geo[str(sh)]['systems'][si]
    im=Image.open(f'crops/pg-{sh:02d}.png')
    l=s['stacks'][k][1]; r=s['stacks'][k][2]
    nv=max(len(s['staves'])-2,1)
    sts=s['staves'][:nv] if voc_only else s['staves']
    t=min(a['top'] for a in sts)-110; b=max(a['bottom'] for a in sts)+(120 if voc_only else 60)
    c=im.crop((l-14,t,r+8,b)).convert('RGB'); d=ImageDraw.Draw(c); d.text((4,2),f'm{mn}',fill=(255,0,0)); return c
mns=[int(a) for a in sys.argv[2:]]; voc='v' in sys.argv[1]
cs=[crop(m,voc) for m in mns]
W=sum(c.width for c in cs)+8*(len(cs)-1); H=max(c.height for c in cs)
out=Image.new('RGB',(W,H),'white'); x=0
for c in cs: out.paste(c,(x,0)); x+=c.width+8
out.save(f'crops/{sys.argv[1]}.png'); print(out.size)
