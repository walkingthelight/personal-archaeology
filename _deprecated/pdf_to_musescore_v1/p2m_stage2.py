# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_stage2.py. Not maintained; paths point at the old scratch folders.
"""
Stage 2: adds part names, key, tempo text, the opening dynamic, character-name labels and title credits to `stage1.musicxml`, writing `stage2.musicxml`.

Project: pdf → MuseScore
Status: active
Needs: stdlib only
"""
import json, re, collections
import xml.etree.ElementTree as ET
geo=json.load(open('omrgeo.json')); tm=json.load(open('textmap.json'))
tree=ET.parse('stage1.musicxml'); root=tree.getroot()
P={p.get('id'):p for p in root.findall('part')}
M={pid:{int(m.get('number')):m for m in p.findall('measure')} for pid,p in P.items()}
log=json.load(open('cleanup_log.json'))
def E(tag,text=None,**a):
    e=ET.Element(tag,{k:str(v) for k,v in a.items()})
    if text is not None: e.text=str(text)
    return e
def sub(p,tag,text=None,**a):
    e=E(tag,text,**a); p.append(e); return e
def first_note_index(m):
    for i,e in enumerate(list(m)):
        if e.tag in('note','harmony'): return i
    return len(m)
def add_dir(m,words=None,placement='above',bold=False,italic=False,sound=None,dyn=None):
    d=E('direction',placement=placement); dt=sub(d,'direction-type')
    if words is not None:
        w=sub(dt,'words',words)
        if bold: w.set('font-weight','bold')
        if italic: w.set('font-style','italic')
    if dyn: dy=sub(dt,'dynamics'); sub(dy,dyn)
    if sound: sub(d,'sound',**sound)
    m.insert(first_note_index(m),d)
# ---- part names ----
names={'P1':('Arabia, La Chocolat, Baby Doll','Chorus'),'P2':('Zidler, Lautrec, Santiago','Zidler'),'P3':('Piano','Pno.')}
for sp in root.find('part-list').findall('score-part'):
    n,a=names[sp.get('id')]; sp.find('part-name').text=n; sp.find('part-abbreviation').text=a
    sp.find('score-instrument/instrument-name').text='Voice' if sp.get('id')!='P3' else 'Piano'
# ---- key C ----
for pid,p in P.items():
    at=p.find('measure/attributes'); d=at.find('divisions'); k=E('key'); sub(k,'fifths',0); at.insert(list(at).index(d)+1,k)
# ---- tempo text + mf ----
add_dir(M['P1'][1],'Heavy Pop',bold=True)
add_dir(M['P3'][1],placement='below',dyn='mf',sound={'dynamics':71})
# ---- character-name labels ----
def part_for(sh,si,y):
    s=geo[str(sh)]['systems'][si]; nv=max(len(s['staves'])-2,1)
    below=[i for i,st in enumerate(s['staves']) if st['top']>y-5]
    row=below[0] if below else len(s['staves'])-1
    return 'P3' if row>=nv else ('P2' if nv==1 else ('P1' if row==0 else 'P2'))
names_w=[w for w in tm if w['kind']=='name' and w['stack'] is not None and w['text'] not in ('Heavy','Pop','HeavyPop')]
# group into lines then blocks
blocks=[]
for w in sorted(names_w,key=lambda w:(w['sheet'],w['system'],w['y'],w['x0'])):
    placed=False
    for b in blocks:
        if b['sheet']==w['sheet'] and b['system']==w['system'] and abs(b['lines'][-1]['y']-w['y'])<8 and w['x0']-b['lines'][-1]['x1']<120 and b['lines'][-1]['stack']==w['stack'] or (b['sheet']==w['sheet'] and b['system']==w['system'] and abs(b['lines'][-1]['y']-w['y'])<8 and 0<=w['x0']-b['lines'][-1]['x1']<120):
            b['lines'][-1]['text']+=' '+w['text']; b['lines'][-1]['x1']=w['x1']; placed=True; break
    if placed: continue
    for b in blocks:
        if b['sheet']==w['sheet'] and b['system']==w['system'] and abs(b['x0']-w['x0'])<15 and 0<w['y']-b['lines'][-1]['y']<50:
            b['lines'].append(dict(text=w['text'],y=w['y'],x1=w['x1'],stack=w['stack'])); placed=True; break
    if placed: continue
    blocks.append(dict(sheet=w['sheet'],system=w['system'],x0=w['x0'],stack=w['stack'],lines=[dict(text=w['text'],y=w['y'],x1=w['x1'],stack=w['stack'])]))
nlab=0
for b in blocks:
    G=geo[str(b['sheet'])]; st_=G['systems'][b['system']]['stacks']; k_=b['stack']
    if k_+1<len(st_) and (b['x0']-st_[k_][1])/(st_[k_][2]-st_[k_][1])>0.9: k_+=1
    gm=G['offset']+sum(len(G['systems'][j]['stacks']) for j in range(b['system']))+k_+1
    y=b['lines'][-1]['y']; part=part_for(b['sheet'],b['system'],y)
    txt='\n'.join(l['text'] for l in b['lines'])
    add_dir(M[part][gm],txt,bold=True); nlab+=1
    print('label',gm,part,repr(txt))
log.append(f'Added {nlab} character-name labels (ZIDLER:, ARABIA / LA CHOCOLAT / BABY DOLL:, ...) and "Heavy Pop" and the one real dynamic (mf, m1 piano)')
# ---- credits / metadata ----
for c in root.findall('credit'): root.remove(c)
def credit(typ,text,x,y,size,just):
    c=E('credit',page=1)
    if typ: sub(c,'credit-type',typ)
    sub(c,'credit-words',text,**{'default-x':x,'default-y':y,'font-size':size,'justify':just,'valign':'top','font-weight':'bold' if typ=='title' else 'normal'})
    return c
cs=[credit('title','CHANDELIER',877,2160,22,'center'),credit('subtitle','from MOULIN ROUGE - THE STAGE MUSICAL',877,2120,10,'center'),
    credit('composer','Words and Music by\nSIA FURLER and\nJESSE SHATKIN',1600,2150,9,'right'),
    credit('rights','Copyright © 2014 EMI Music Publishing Ltd. UK, EMI April Music Inc. and Aidenjulius Music\nAll Rights Administered by Sony/ATV Music Publishing LLC, 424 Church Street, Suite 1200, Nashville, TN 37219\nInternational Copyright Secured All Rights Reserved',877,100,7,'center')]
pl=root.find('part-list'); i=list(root).index(pl)
for c in reversed(cs): root.insert(i,c)
mt=root.find('movement-title')
if mt is not None: mt.text='Chandelier'
ident=root.find('identification')
for c in ident.findall('creator'): ident.remove(c)
ident.insert(0,E('creator','Sia Furler and Jesse Shatkin',type='composer'))
ET.indent(root,'  ')
hdr='<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n'
open('stage2.musicxml','w').write(hdr+ET.tostring(root,encoding='unicode'))
json.dump(log,open('cleanup_log.json','w'))
