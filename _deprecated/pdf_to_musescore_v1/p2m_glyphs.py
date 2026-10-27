# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_glyphs.py. Not maintained; paths point at the old scratch folders.
"""
Prints the note heads (x position, pitch, glyph) read straight from the PDF for the measures given on the command line, as ground truth when repairing a measure.

Project: pdf → MuseScore
Status: active
Needs: pip: pdfplumber
"""
import pdfplumber, json, collections, sys
geo=json.load(open('omrgeo.json')); pdf=pdfplumber.open('chand.pdf'); K=300/72
LET=['C','D','E','F','G','A','B']
import xml.etree.ElementTree as ET
root=ET.parse('stage2.musicxml').getroot()
P={p.get('id'):{int(m.get('number')):m for m in p.findall('measure')} for p in root.findall('part')}
def diat(step,octv): return octv*7+LET.index(step)
clef={}
for pid,ms in P.items():
    cur={}
    for mn in sorted(ms):
        for c in ms[mn].findall('attributes/clef'): cur[c.get('number','1')]=(c.findtext('sign'),int(c.findtext('line')))
        for stn in ('1','2'):
            if stn in cur: clef[(pid,stn,mn)]=cur[stn]
BOT={('G',2):diat('E',4),('F',4):diat('G',2)}
def locate(mn):
    for sh in range(2,10):
        G=geo[str(sh)]; off=G['offset']; tot=sum(len(s['stacks']) for s in G['systems'])
        if off<mn<=off+tot:
            r=mn-off-1
            for si,s in enumerate(G['systems']):
                if r<len(s['stacks']): return sh,si,r
                r-=len(s['stacks'])
def glyph_heads(mn):
    sh,si,k=locate(mn); G=geo[str(sh)]; s=G['systems'][si]; p=pdf.pages[sh-1]; H=p.height
    nv=max(len(s['staves'])-2,1); l,r=s['stacks'][k][1],s['stacks'][k][2]
    out=collections.defaultdict(list)
    for c in p.chars:
        if 'Doremi' not in c['fontname'] or ord(c['text'][0]) not in (207,250,119) or c['size']>20: continue
        x=c['matrix'][4]*K; y=(H-c['matrix'][5])*K
        if not(l-2<=x<r): continue
        row=min(range(len(s['staves'])),key=lambda i:abs((s['staves'][i]['top']+s['staves'][i]['bottom'])/2-y))
        st=s['staves'][row]
        if abs((st['top']+st['bottom'])/2-y)>150: continue
        part='P3' if row>=nv else ('P2' if nv==1 else ('P1' if row==0 else 'P2')); stn=str(row-nv+1) if part=='P3' else '1'
        cl=clef.get((part,stn,mn),('G',2)); sp=(st['bottom']-st['top'])/4
        idx=BOT[cl]+round((st['bottom']-y)/(sp/2))
        out[(part,stn)].append((round(x-l),LET[idx%7]+str(idx//7),{207:'Ï',250:'ú',119:'w'}[ord(c['text'][0])]))
    return {k:sorted(v) for k,v in out.items()}, (r-l)
if __name__=='__main__':
    for mn in map(int,sys.argv[1:]):
        g,w=glyph_heads(mn); print('m',mn,'width',w)
        for k,v in sorted(g.items()): print('  PDF',k,[(x,p,t) for x,p,t in v])
