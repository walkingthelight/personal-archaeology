# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_omrgeo.py. Not maintained; paths point at the old scratch folders.
"""
Reads the Audiveris sheet XML for pages 2-9 of the Chandelier score and saves each system's measures, staves, note heads and rests with pixel coordinates to `omrgeo.json`, the geometry every other p2m script uses.

Project: pdf → MuseScore
Status: active
Needs: stdlib only
"""
import xml.etree.ElementTree as ET, json, glob
out={}
offset=0
for sh in range(2,10):
    r=ET.parse(f'omr/sheet#{sh}/sheet#{sh}.xml').getroot(); pg=r.find('page')
    systems=[]
    for si,s in enumerate(pg.findall('system')):
        stacks=[(int(st.get('id')),int(st.get('left')),int(st.get('right'))) for st in s.findall('stack')]
        staves=[]
        for part in s.findall('part'):
            for stf in part.findall('staff'):
                ys=[int(p.get('y')) for l in stf.find('lines') for p in l.findall('point')[:1]]
                staves.append(dict(id=int(stf.get('id')),part=int(part.get('id')),top=min(ys),bottom=max(ys),left=int(stf.get('left')),right=int(stf.get('right'))))
        inters=s.find('sig/inters')
        heads=[];rests=[]
        for e in inters:
            if e.tag=='head':
                b=e.find('bounds'); heads.append((int(b.get('x'))+int(b.get('w'))//2,int(b.get('y'))+int(b.get('h'))//2,int(e.get('staff')),e.get('shape')))
            elif e.tag=='rest':
                b=e.find('bounds'); rests.append((int(b.get('x'))+int(b.get('w'))//2,int(b.get('y'))+int(b.get('h'))//2,int(e.get('staff')),e.get('shape')))
        systems.append(dict(stacks=stacks,staves=staves,heads=heads,rests=rests))
    out[sh]=dict(systems=systems,offset=offset)
    n=sum(len(s['stacks']) for s in systems); offset+=n
    print('sheet',sh,'systems',len(systems),'stacks/sys',[len(s['stacks']) for s in systems],'staves/sys',[len(s['staves']) for s in systems],'offset',out[sh]['offset'])
print('total measures',offset)
json.dump(out,open('omrgeo.json','w'))
