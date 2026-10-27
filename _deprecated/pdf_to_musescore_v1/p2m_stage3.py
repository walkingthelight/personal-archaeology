# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_stage3.py. Not maintained; paths point at the old scratch folders.
"""
Stage 3: puts a red 'CHECK vs PDF' marker on every measure flagged by `suspects.json` or `verify_bad.json` (except ones already verified) and writes `Chandelier_checkpoint.musicxml` and `flagged.txt`.

Project: pdf → MuseScore
Status: active
Needs: stdlib only
"""
import json, collections
import xml.etree.ElementTree as ET
tree=ET.parse('stage2.musicxml'); root=tree.getroot()
P={p.get('id'):{int(m.get('number')):m for m in p.findall('measure')} for p in root.findall('part')}
flags=collections.defaultdict(list)
VERIFIED={('P2',6),('P2',7)}   # repaired and confirmed against the PDF glyphs
for k,v in json.load(open('suspects.json')).items():
    part,mn=k.split('|'); flags[(part,int(mn))]+=v
for (key,a,b) in json.load(open('verify_bad.json')):
    part,stn,mn=key; 
    ca=collections.Counter(a); cb=collections.Counter(b)
    flags[(part,mn)].append('PDF notes missing: '+','.join((ca-cb).elements()) if (ca-cb) else 'pitch mismatch')
def E(tag,text=None,**a):
    e=ET.Element(tag,{k:str(v) for k,v in a.items()})
    if text is not None: e.text=str(text)
    return e
for k in list(flags):
    if k in VERIFIED: del flags[k]
n=0
for (part,mn),why in sorted(flags.items()):
    m=P[part][mn]
    d=E('direction',placement='above'); dt=ET.SubElement(d,'direction-type'); w=ET.SubElement(dt,'words'); w.text='CHECK vs PDF'; w.set('color','#FF0000'); w.set('font-weight','bold')
    # place before first note
    idx=next((i for i,e in enumerate(list(m)) if e.tag in('note',)),len(m)); m.insert(idx,d); n+=1
ET.indent(root,'  ')
hdr='<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n'
open('Chandelier_checkpoint.musicxml','w').write(hdr+ET.tostring(root,encoding='unicode'))
out=[f'{part} m{mn}: '+'; '.join(dict.fromkeys(why)) for (part,mn),why in sorted(flags.items(),key=lambda t:(t[0][1],t[0][0]))]
open('flagged.txt','w').write('\n'.join(out)); print(n,'flagged'); print('\n'.join(out))
