# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_tuplets.py. Not maintained; paths point at the old scratch folders.
"""
Compares the tuplet numerals actually printed in the Chandelier PDF with the tuplets Audiveris wrote, listing invented and missed ones per measure and part, and writes `tuplets.json`.

Project: pdf → MuseScore
Status: active
Needs: pip: pdfplumber
"""
import pdfplumber, json, collections
import xml.etree.ElementTree as ET
geo=json.load(open('omrgeo.json')); pdf=pdfplumber.open('chand.pdf'); K=300/72
real=[]  # (measure, staffrow, relx, text)
for sh in range(2,10):
    p=pdf.pages[sh-1]
    for w in p.extract_words(extra_attrs=['fontname','size'],x_tolerance=1):
        if 'Italic' in w['fontname'] and 'Bold' not in w['fontname'] and w['text'] in ('3','5','6'):
            x=w['x0']*K; y=(w['top']+w['bottom'])/2*K
            for si,s in enumerate(geo[str(sh)]['systems']):
                t=min(a['top'] for a in s['staves']); b=max(a['bottom'] for a in s['staves'])
                if t-150<=y<=b+150:
                    for k,(sid,l,r) in enumerate(s['stacks']):
                        if l-6<=x<r:
                            gm=geo[str(sh)]['offset']+sum(len(geo[str(sh)]['systems'][j]['stacks']) for j in range(si))+k+1
                            row=min(range(len(s['staves'])),key=lambda i:abs((s['staves'][i]['top']+s['staves'][i]['bottom'])/2-y))
                            nv=max(len(s['staves'])-2,1)
                            part='P3' if row>=nv else ('P2' if nv==1 else ('P1' if row==0 else 'P2'))
                            real.append((gm,part,round((x-l)/(r-l),2),w['text']))
real.sort()
print('real numerals',len(real))
byp=collections.Counter((m,p) for m,p,_,_ in real)
root=ET.parse('x/chand.xml').getroot()
aud=collections.Counter()
for p in root.findall('part'):
    for m in p.findall('measure'):
        n=len([t for t in m.iter('tuplet') if t.get('type')=='start'])
        if n: aud[(int(m.get('number')),p.get('id'))]=n
print('real per (measure,part):',sorted(byp.items()))
print('audiveris per (measure,part):',sorted(aud.items()))
inv=[k for k in aud if k not in byp]; miss=[k for k in byp if k not in aud]
print('INVENTED (audiveris only):',sorted(inv)); print('MISSED (pdf only):',sorted(miss))
json.dump(dict(real=real,inv=inv,miss=miss),open('tuplets.json','w'))
