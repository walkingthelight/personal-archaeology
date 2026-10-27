# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_textmap.py. Not maintained; paths point at the old scratch folders.
"""
Classifies every text word on the Chandelier PDF (lyric, chord, character name, tuplet numeral, other) by where it falls relative to the Audiveris staves and measures, and writes `textmap.json`.

Project: pdf → MuseScore
Status: active
Needs: pip: pdfplumber
"""
import pdfplumber, json, re
geo=json.load(open('omrgeo.json')); pdf=pdfplumber.open('chand.pdf'); K=300/72
CHORD=re.compile(r'^[A-G][#b♯♭]?(m|maj|min|dim|aug|sus|add)?\d*(/[A-G][#b]?)?$')
def words(p):
    ws=p.extract_words(extra_attrs=['fontname','size'],x_tolerance=1.0,y_tolerance=2,keep_blank_chars=False)
    return [w for w in ws if 'Times' in w['fontname']]
res=[]
for sh in range(2,10):
    p=pdf.pages[sh-1]; G=geo[str(sh)]; sysl=G['systems']
    for w in words(p):
        x0,x1,top,bot=w['x0']*K,w['x1']*K,w['top']*K,w['bottom']*K
        cy=(top+bot)/2; bold='Bold' in w['fontname']
        if top>3060 or w['text'] in ('Musicnotes.com',): continue
        # find system
        best=None
        for si,s in enumerate(sysl):
            st=s['staves']; t=min(a['top'] for a in st); b=max(a['bottom'] for a in st)
            if t-150<=cy<=b+120: best=si
        if best is None: res.append(dict(sheet=sh,text=w['text'],kind='unassigned',x=round(x0),y=round(cy))); continue
        s=sysl[best]; nv=max(len(s['staves'])-2,1)
        vocals=s['staves'][:nv]
        kind='?'; staffidx=None
        first=vocals[0]
        if 'Italic' in w['fontname'] and not bold and w['text'].strip() in ('3','5','6','4','7','8'): kind='tuplet-num'
        elif bold: kind='name'
        elif cy<first['top']-2: kind='chord' if CHORD.match(w['text']) else 'text-above'
        else:
            for vi,v in enumerate(vocals):
                nxt=s['staves'][vi+1]['top'] if vi+1<len(s['staves']) else 1e9
                if v['bottom']<=cy<nxt: kind='lyric'; staffidx=vi
            if kind=='?': kind='other'
        stack=None
        xs=(x0+x1)/2 if kind=='lyric' else x0
        for k,(sid,l,r) in enumerate(s['stacks']):
            if l-6<=xs<r: stack=k
        res.append(dict(sheet=sh,system=best,text=w['text'],kind=kind,staff=staffidx,stack=stack,x0=round(x0),x1=round(x1),y=round(cy),bold=bold,nv=nv))
json.dump(res,open('textmap.json','w'))
import collections
print(collections.Counter(r['kind'] for r in res))

