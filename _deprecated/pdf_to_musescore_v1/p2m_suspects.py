# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_suspects.py. Not maintained; paths point at the old scratch folders.
"""
Flags measures where Audiveris's output looks wrong (note-onset count differing from the detected note heads, or a bar that does not add up to four quarters) and writes them to `suspects.json`.

Project: pdf → MuseScore
Status: active
Needs: stdlib only
"""
import json, collections, sys
import xml.etree.ElementTree as ET
geo=json.load(open('omrgeo.json'))
fn=sys.argv[1] if len(sys.argv)>1 else 'stage1.musicxml'
root=ET.parse(fn).getroot()
P={p.get('id'):{int(m.get('number')):m for m in p.findall('measure')} for p in root.findall('part')}
def cluster(xs,gap=12):
    xs=sorted(xs); out=[]
    for x in xs:
        if out and x-out[-1][-1]<=gap: out[-1].append(x)
        else: out.append([x])
    return out
DIV={}
for pid,ms in P.items():
    d=None
    for mn in sorted(ms):
        a=ms[mn].find('attributes/divisions')
        if a is not None: d=int(a.text)
        DIV[(pid,mn)]=d
sus=collections.defaultdict(list)
for sh in range(2,10):
    G=geo[str(sh)]; base=G['offset']
    gm=base
    for si,s in enumerate(G['systems']):
        nv=max(len(s['staves'])-2,1)
        for k,(sid_,l,r) in enumerate(s['stacks']):
            gm+=1
            for stf,st in enumerate(s['staves']):
                if stf<nv: part='P2' if nv==1 else ('P1' if stf==0 else 'P2')
                else: part='P3'
                m=P[part][gm]
                ons_x=cluster([h[0] for h in s['heads']+s['rests'] if h[2]==st['id'] and l<=h[0]<=r])
                if part=='P3':
                    # piano: count chord-leaders per staff
                    stn=str(stf-nv+1)
                    notes=[n for n in m.findall('note') if n.find('chord') is None and (n.findtext('staff','1')==stn)]
                    # onsets across voices can overlap; compare loosely
                    total=None
                else:
                    notes=[n for n in m.findall('note') if n.find('chord') is None]
                if part!='P3':
                    # merged-measure-rest counts as one onset
                    mr=[n for n in notes if n.find('rest') is not None and n.find('rest').get('measure')=='yes']
                    if len(ons_x)!=len(notes) and not mr:
                        sus[(gm,part)].append(f'onsets omr {len(ons_x)} vs xml {len(notes)}')
                    tot=sum(int(n.findtext('duration')) for n in notes if n.find('grace') is None)
                    if tot!=DIV[(part,gm)]*4: sus[(gm,part)].append(f'bar sums {tot/DIV[(part,gm)]} quarters')
for pid in ('P3',):
    for mn,m in P[pid].items():
        d=DIV[(pid,mn)]
        by=collections.defaultdict(int)
        for n in m.findall('note'):
            if n.find('chord') is None and n.find('grace') is None: by[(n.findtext('staff','1'),n.findtext('voice','1'))]+=int(n.findtext('duration'))
        for k,v in by.items():
            if v!=d*4: sus[(mn,'P3')].append(f'staff {k[0]} voice {k[1]} sums {v/d} quarters')
json.dump({f'{k[1]}|{k[0]}':v for k,v in sus.items()},open('suspects.json','w'))
print(len(sus),'suspect (measure,part)')
for k in sorted(sus): print(k,sus[k])
