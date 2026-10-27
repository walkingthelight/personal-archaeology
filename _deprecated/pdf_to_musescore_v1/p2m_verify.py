# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_verify.py. Not maintained; paths point at the old scratch folders.
"""
Checks every note pitch in a MusicXML file against the note heads actually printed in the PDF (by staff position and clef) and writes the mismatched staff-measures to `verify_bad.json`.

Project: pdf → MuseScore
Status: active
Needs: pip: pdfplumber
"""
import pdfplumber, json, collections, sys
import xml.etree.ElementTree as ET
geo=json.load(open('omrgeo.json')); pdf=pdfplumber.open('chand.pdf'); K=300/72
fn=sys.argv[1] if len(sys.argv)>1 else 'stage2.musicxml'
root=ET.parse(fn).getroot()
P={p.get('id'):{int(m.get('number')):m for m in p.findall('measure')} for p in root.findall('part')}
LET=['C','D','E','F','G','A','B']
def pname(step_idx): return LET[step_idx%7]+str(step_idx//7)
def diat(step,octv): return octv*7+LET.index(step)
# clef tracking: (part,staff)-> {measure: clef}
clef={}
for pid,ms in P.items():
    cur={}
    for mn in sorted(ms):
        for c in ms[mn].findall('attributes/clef'):
            cur[c.get('number','1')]=(c.findtext('sign'),int(c.findtext('line')))
        for stn in ('1','2'):
            if stn in cur: clef[(pid,stn,mn)]=cur[stn]
        # keep previous if unchanged handled by dict carry
    # fill
BOT={('G',2):diat('E',4),('F',4):diat('G',2),('C',3):diat('F',3),('C',4):diat('D',3)}  # bottom line diatonic index by clef
def bottom_idx(c): return BOT[c]
# PDF heads
HEADS={207,250,119}
res=collections.defaultdict(list)
for sh in range(2,10):
    G=geo[str(sh)]; p=pdf.pages[sh-1]; H=p.height
    chars=[c for c in p.chars if 'Doremi' in c['fontname'] and ord(c['text'][0]) in HEADS and c['size']<20]
    gm=G['offset']
    for si,s in enumerate(G['systems']):
        nv=max(len(s['staves'])-2,1)
        for k,(sid_,l,r) in enumerate(s['stacks']):
            gm+=1
        base=G['offset']+sum(len(G['systems'][j]['stacks']) for j in range(si))
        for c in chars:
            x=c['matrix'][4]*K; ypt=H-c['matrix'][5]; y=ypt*K
            if not(min(a['top'] for a in s['staves'])-90<=y<=max(a['bottom'] for a in s['staves'])+90): continue
            for k,(sid_,l,r) in enumerate(s['stacks']):
                if l-2<=x<r:
                    row=min(range(len(s['staves'])),key=lambda i:abs((s['staves'][i]['top']+s['staves'][i]['bottom'])/2-y))
                    st=s['staves'][row]
                    part='P3' if row>=nv else ('P2' if nv==1 else ('P1' if row==0 else 'P2'))
                    stn=str(row-nv+1) if part=='P3' else '1'
                    mn=base+k+1
                    cl=clef.get((part,stn,mn),('G',2))
                    bot_y=st['bottom']          # px
                    sp=(st['bottom']-st['top'])/4.0
                    steps=round((bot_y-y)/(sp/2))
                    idx=bottom_idx(cl)+steps
                    res[(part,stn,mn)].append(pname(idx))
                    break
# XML side
xml=collections.defaultdict(list)
for pid,ms in P.items():
    for mn,m in ms.items():
        for n in m.findall('note'):
            if n.find('pitch') is None or n.findtext('notehead')=='x': continue
            stn=n.findtext('staff','1')
            idx=diat(n.findtext('pitch/step'),int(n.findtext('pitch/octave')))
            xml[(pid,stn,mn)].append(pname(idx))
bad=[]
keys=set(res)|set(xml)
for k in sorted(keys,key=lambda k:(k[2],k[0],k[1])):
    a=sorted(res.get(k,[])); b=sorted(xml.get(k,[]))
    if a!=b: bad.append((k,a,b))
print('staff-measures compared',len(keys),'mismatched',len(bad))
out=[]
for k,a,b in bad:
    ca=collections.Counter(a); cb=collections.Counter(b)
    miss=list((ca-cb).elements()); extra=list((cb-ca).elements())
    print(k,'PDF has more:',miss,'| XML has more:',extra)
json.dump([(k,a,b) for k,a,b in bad],open('verify_bad.json','w'))
