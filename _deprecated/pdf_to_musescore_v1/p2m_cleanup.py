# DEPRECATED 2026-10-26 — Chandelier-only scripts of the first pdf-to-musescore run, replaced by lib/scorekit + py scripts/pdf_to_musescore/p2m.py (equivalence shown on Chandelier: all 1,988 pitches, 1,180 chords and the ties identical; ADR 0005).
# Moved from: py scripts/p2m_cleanup.py. Not maintained; paths point at the old scratch folders.
"""
Stage 1 repair of Audiveris's MusicXML for Chandelier: strips invented articulations, tuplets and dynamics, restores dropped notes (tied whole notes, clap noteheads, triplets), rebuilds lyrics and chord symbols from the PDF text layer, and writes `stage1.musicxml` with a change log.

Project: pdf → MuseScore
Status: active
Needs: pip: pdfplumber; programs: Audiveris
"""
import json, re, collections, copy, sys
import xml.etree.ElementTree as ET
import pdfplumber
geo = json.load(open('omrgeo.json')); tm = json.load(open('textmap.json')); tup = json.load(open('tuplets.json'))
pdf = pdfplumber.open('chand.pdf'); K = 300 / 72
tree = ET.parse('x/chand.xml'); root = tree.getroot()
log = []
P = {p.get('id'): p for p in root.findall('part')}
M = {pid: {int(m.get('number')): m for m in p.findall('measure')} for pid, p in P.items()}

def E(tag, text=None, **a):
    e = ET.Element(tag, {k: str(v) for k, v in a.items()})
    if text is not None: e.text = str(text)
    return e
def sub(p, tag, text=None, **a):
    e = E(tag, text, **a); p.append(e); return e

# ---------- 1. strip Audiveris lyrics, dynamics, harmony ----------
for pid, ms in M.items():
    for m in ms.values():
        for n in m.findall('note'):
            for l in n.findall('lyric'): n.remove(l)
        for d in m.findall('direction'):
            m.remove(d)
        for h in m.findall('harmony'): m.remove(h)
log.append('Removed all Audiveris lyrics, chords, and direction marks (dynamics, stray text); rebuilt from the PDF text layer')

# ---------- 1b. articulations / ornaments ----------
KEEP_ACCENT={('P3',25),('P3',58)}
removed=collections.Counter()
for pid,ms in M.items():
    for mn,m in ms.items():
        for n in m.findall('note'):
            nt=n.find('notations')
            if nt is None: continue
            for a in nt.findall('articulations'):
                for x in list(a):
                    if x.tag=='accent' and (pid,mn) in KEEP_ACCENT: continue
                    a.remove(x); removed[x.tag]+=1
                if len(a)==0: nt.remove(a)
            for o in nt.findall('ornaments'):
                removed['ornament']+=len(o); nt.remove(o)
            if nt.find('fermata') is not None and not (pid=='P3' and mn==114): nt.remove(nt.find('fermata')); removed['fermata']+=1
            if len(nt)==0: n.remove(nt)
# real fermatas at m114 (vocal + both piano staves)
def fermata(n):
    nt=n.find('notations')
    if nt is None: nt=sub(n,'notations')
    if nt.find('fermata') is None: sub(nt,'fermata',type='upright')
for pid in ('P2','P3'):
    for n in M[pid][114].findall('note'):
        if pid=='P2' and n.find('chord') is not None: continue
        fermata(n) if pid=='P3' else None
P2last=[n for n in M['P2'][114].findall('note')]
if P2last: fermata(P2last[-1] if P2last[-1].find('chord') is None else P2last[0])
log.append('Stripped invented articulations/ornaments '+str(dict(removed))+'; kept the piano accents at m25 and m58; fermata on all staves at m114')

# ---------- 2. invented tuplets ----------
def divisions_by_measure(pid):
    d = None; out = {}
    for m in P[pid].findall('measure'):
        a = m.find('attributes/divisions')
        if a is not None: d = int(a.text)
        out[int(m.get('number'))] = d
    return out
DIV = {pid: divisions_by_measure(pid) for pid in P}
QV = {'whole': 4, 'half': 2, 'quarter': 1, 'eighth': .5, '16th': .25, '32nd': .125, '64th': .0625}
def untuplet(m, div):
    for n in m.findall('note'):
        tmod = n.find('time-modification')
        if tmod is None: continue
        n.remove(tmod)
        nt = n.find('notations')
        if nt is not None:
            for t in nt.findall('tuplet'): nt.remove(t)
            if len(nt) == 0: n.remove(nt)
        v = QV[n.findtext('type')] * (1.5 if n.find('dot') is not None else 1)
        n.find('duration').text = str(round(div * v))
for mn, pid in tup['inv']:
    untuplet(M[pid][mn], DIV[pid][mn])
log.append('Removed invented tuplets Audiveris made at m8 (P2), m19-24 (P2), m22 (P1)')


# ---------- 2b. missed tuplets (PDF has a "3" but Audiveris made plain notes) ----------
def cluster(xs, gap=12):
    xs = sorted(xs); out = []
    for x in xs:
        if out and x - out[-1][-1] <= gap: out[-1].append(x)
        else: out.append([x])
    return [sum(c) / len(c) for c in out]
def all_onsets(m):
    return [(i,n) for i,n in enumerate(m.findall('note')) if n.find('chord') is None]
def measure_sum(m):
    return sum(int(n.findtext('duration')) for n in m.findall('note') if n.find('chord') is None and n.find('grace') is None)
def apply_triplet(notes):
    for n in notes:
        if n.find('time-modification') is not None: return False
    for n in notes:
        tmod=E('time-modification'); sub(tmod,'actual-notes',3); sub(tmod,'normal-notes',2)
        t=n.find('type'); n.insert(list(n).index(t)+1, tmod)
        d=n.find('duration'); d.text=str(round(int(d.text)*2/3))
    return True
def undo_triplet(notes,olds):
    for n,(tm_,d) in zip(notes,olds):
        n.remove(n.find('time-modification')); n.find('duration').text=d
def geom(sh,si,k,part,stf):
    G=geo[str(sh)]; s=G['systems'][si]; st=s['stacks'][k]; sid=s['staves'][stf]['id']
    xs=[(h[0]) for h in s['heads']+s['rests'] if h[2]==sid and st[1]<=h[0]<=st[2]]
    return cluster(xs)
fixed=[];unfixed=[]
for (mn,part,rel,txt) in tup['real']:
    if part=='P3': continue
    m=M[part][mn]; exp=DIV[part][mn]*4
    if measure_sum(m)==exp: continue
    # locate geometry for this measure
    sh=si=k=None
    for s_ in range(2,10):
        G=geo[str(s_)]; off=G['offset']; tot=sum(len(x['stacks']) for x in G['systems'])
        if off<mn<=off+tot:
            sh=s_; r_=mn-off-1
            for si_,sy in enumerate(G['systems']):
                if r_<len(sy['stacks']): si=si_; k=r_; break
                r_-=len(sy['stacks'])
            break
    G=geo[str(sh)]; s=G['systems'][si]; nv=max(len(s['staves'])-2,1)
    stf=0 if nv==1 else (0 if part=='P1' else 1)
    X=geom(sh,si,k,part,stf); st=s['stacks'][k]
    ons=all_onsets(m)
    if len(X)!=len(ons): unfixed.append((mn,part,'onsets %d vs omr %d'%(len(ons),len(X)))); continue
    nx=st[1]+rel*(st[2]-st[1])   # numeral x in px (rel measured from its own text x0; use as is)
    cands=[]
    for a in range(len(ons)-2):
        cx=sum(X[a:a+3])/3; cands.append((abs(cx-nx),a))
    cands.sort(); done=False
    for _,a in cands:
        grp=[n for _,n in ons[a:a+3]]
        old=[(None,n.findtext('duration')) for n in grp]
        if apply_triplet(grp):
            if measure_sum(m)==exp: fixed.append((mn,part)); done=True; break
            undo_triplet(grp,old)
    if not done: unfixed.append((mn,part,'no triple made the bar sum to %d (now %d)'%(exp,measure_sum(m))))
log.append(f'Added missed triplets at {sorted(fixed)}; could not repair {unfixed}')


# ---------- 2c. certain repairs found by the PDF-glyph verifier ----------
def set_beams(notes):
    for n in notes:
        for b in n.findall('beam'): n.remove(b)
    for i,n in enumerate(notes):
        b=E('beam',number=1); b.text='begin' if i==0 else 'end'
        t=n.find('type'); idx=list(n).index(n.find('stem')) +1 if n.find('stem') is not None else list(n).index(t)+1
        n.insert(idx,b)
for mn in (6,7):
    m=M['P2'][mn]; notes=m.findall('note'); last=notes[-1]
    assert last.findtext('pitch/step')=='D' and last.findtext('duration')=='12', (mn,last.findtext('duration'))
    a=copy.deepcopy(last); b=copy.deepcopy(last)
    for x,(step,oct_) in ((a,('B',3)),(b,('C',4))):
        x.find('pitch/step').text=step; x.find('pitch/octave').text=str(oct_)
        x.find('duration').text='3'; x.find('type').text='eighth'
    idx=list(m).index(last); m.remove(last); m.insert(idx,a); m.insert(idx+1,b)
    set_beams([a,b])
    for n in (a,b):
        for l in n.findall('lyric'): n.remove(l)
log.append('m6 and m7 (voice): last beat was a half-note D; the PDF has two beamed eighths B3 C4')
LH={44:('F',3,'F',2),46:('G',3,'G',2),48:('E',3,'E',2),50:('F',3,'F',2),52:('F',3,'F',2),54:('G',3,'G',2),56:('E',3,'E',2)}
def whole(step,octv,voice):
    n=E('note'); p=sub(n,'pitch'); sub(p,'step',step); sub(p,'octave',octv); sub(n,'duration',24)
    sub(n,'tie',type='stop'); sub(n,'voice',voice); sub(n,'type','whole'); sub(n,'staff',2)
    nt=sub(n,'notations'); sub(nt,'tied',type='stop'); return n
for mn,(s1,o1,s2,o2) in LH.items():
    m=M['P3'][mn]
    m.append(E('backup')); m[-1].append(E('duration','24'))
    m.append(whole(s1,o1,5)); m.append(E('backup')); m[-1].append(E('duration','24')); m.append(whole(s2,o2,6))
log.append('Piano left hand m44-56 (even): added the tied whole notes (octave pairs) Audiveris dropped')


# ---------- 2d. piano fixes ----------
def clap(dur=6):
    n=E('note'); p=sub(n,'pitch'); sub(p,'step','A'); sub(p,'octave',4); sub(n,'duration',dur); sub(n,'voice',1)
    sub(n,'type','quarter'); sub(n,'stem','up'); sub(n,'notehead','x'); sub(n,'staff',1); return n
def first_backup_idx(m):
    for i,e in enumerate(list(m)):
        if e.tag=='backup': return i
for mn in (6,7):                      # RH whole-measure rest had length 30 instead of 24
    m=M['P3'][mn]
    for n in m.findall('note'):
        if n.findtext('staff')=='1' and n.find('rest') is not None and n.findtext('duration')=='30': n.find('duration').text='24'
    for b in m.findall('backup'):
        if b.findtext('duration')=='30': b.find('duration').text='24'
    # LH voice 5 in these bars: backup30 -> 24 handled above; also its notes sum
for mn in (76,78,80):                 # half rest, clap, quarter rest
    m=M['P3'][mn]; bi=first_backup_idx(m)
    m.insert(bi-1,clap())             # between half rest and quarter rest
    m[first_backup_idx(m)].find('duration').text='24'
m=M['P3'][82]; bi=first_backup_idx(m)
for _ in range(3): m.insert(bi,clap()); bi+=1
m[first_backup_idx(m)].find('duration').text='24'
# m80 LH: four quarter A2 in one voice
m=M['P3'][80]; bs=[i for i,e in enumerate(list(m)) if e.tag=='backup']
lh_start=bs[0]+1
for e in list(m)[lh_start:]: m.remove(e)
for i in range(4):
    n=E('note'); p=sub(n,'pitch'); sub(p,'step','A'); sub(p,'octave',2); sub(n,'duration',6); sub(n,'voice',5); sub(n,'type','quarter'); sub(n,'stem','up'); sub(n,'staff',2); m.append(n)
log.append('Piano right hand m76, 78, 80, 82: restored the clap notes (x noteheads) Audiveris dropped; fixed m6-7 rest length and the m80 left hand')

# ---------- 3. lyrics ----------
def leaders(m):
    return [(i, n, any(t.get('type') == 'stop' for t in n.findall('tie')))
            for i, n in enumerate(m.findall('note')) if n.find('rest') is None and n.find('chord') is None]
def cluster(xs, gap=12):
    xs = sorted(xs); out = []
    for x in xs:
        if out and x - out[-1][-1] <= gap: out[-1].append(x)
        else: out.append([x])
    return [sum(c) / len(c) for c in out]

# lyric lines: (sheet, system, staff) -> words sorted by x
lines = collections.defaultdict(list)
for w in tm:
    if w['kind'] == 'lyric': lines[(w['sheet'], w['system'], w['staff'])].append(w)
page_lines = {}
def hlines(sh):
    if sh not in page_lines:
        p = pdf.pages[sh - 1]
        page_lines[sh] = [l for l in p.lines if abs(l['top'] - l['bottom']) < 0.6 and (l['x1'] - l['x0']) > 2]
    return page_lines[sh]
def pdfwords(sh):
    p = pdf.pages[sh - 1]
    return {(round(w['x0'] * K), w['text']): w for w in p.extract_words(extra_attrs=['fontname', 'size'], x_tolerance=1.0, y_tolerance=2) if 'Times' in w['fontname']}

stream = collections.defaultdict(list)   # part -> list of syllable dicts in reading order
issues = []
for (sh, si, stf), ws in sorted(lines.items()):
    ws.sort(key=lambda w: w['x0'])
    G = geo[str(sh)]; s = G['systems'][si]; nv = max(len(s['staves']) - 2, 1)
    part = 'P2' if nv == 1 else ('P1' if stf == 0 else 'P2')
    pw = pdfwords(sh)
    toks = []
    for w in ws:
        t = w['text']
        src = pw.get((w['x0'], t))
        bot = src['bottom'] if src else None
        if t == '-':
            toks.append(dict(text='-', x0=w['x0'], x1=w['x1'], stack=w['stack'])); continue
        parts = [p for p in re.split(r'(?<=[A-Za-z’\'])-(?=[A-Za-z])', t) if p]
        if len(parts) > 1:
            tot = sum(len(p) for p in parts); acc = 0; wd = w['x1'] - w['x0']
            for i, p in enumerate(parts):
                toks.append(dict(text=p, x0=w['x0'] + wd * acc / tot, x1=w['x0'] + wd * (acc + len(p)) / tot, stack=w['stack'], hy_next=(i < len(parts) - 1), bot=bot, last=(i == len(parts) - 1), pdf_x1=(src['x1'] if src else None)))
                acc += len(p)
        else:
            toks.append(dict(text=t, x0=w['x0'], x1=w['x1'], stack=w['stack'], bot=bot, last=True, pdf_x1=(src['x1'] if src else None)))
    syl = []
    for i, t in enumerate(toks):
        if t['text'] == '-':
            if syl: syl[-1]['hy_next'] = True
            continue
        d = dict(t); d.setdefault('hy_next', False); d['sheet'] = sh; d['system'] = si; d['stf'] = stf; d['part'] = part
        syl.append(d)
    # extension lines
    for d in syl:
        if d.get('bot') is None or not d.get('last'): continue
        x1pt = d['pdf_x1']
        for l in hlines(sh):
            if d['bot'] - 4.5 <= l['top'] <= d['bot'] + 1.5 and x1pt - 2 <= l['x0'] <= x1pt + 9 and (l['x1'] - l['x0']) > 4:
                d['extend'] = True; break
    # group by stack
    bystack = collections.defaultdict(list)
    for d in syl: bystack[d['stack']].append(d)
    for k, sy in sorted(bystack.items()):
        if k is None: issues.append((sh, si, 'syllable outside stacks', [d['text'] for d in sy])); continue
        gm = G['offset'] + sum(len(G['systems'][j]['stacks']) for j in range(si)) + k + 1
        m = M[part].get(gm)
        L = leaders(m)
        sid = s['staves'][stf]['id']; st = s['stacks'][k]
        X = cluster([h[0] for h in s['heads'] if h[2] == sid and st[1] <= h[0] <= st[2]])
        for d in sy: d['measure'] = gm
        if len(X) == len(L) and len(sy) <= len(X):
            INF = 1e9; n_s, n_x = len(sy), len(X)
            cost = [[INF] * n_x for _ in range(n_s)]
            for i, d in enumerate(sy):
                for j in range(n_x):
                    cost[i][j] = abs(X[j] - (d['x0'] + 8)) + (80 if L[j][2] else 0)
            dp = [[INF] * n_x for _ in range(n_s)]; bk = [[None] * n_x for _ in range(n_s)]
            for j in range(n_x): dp[0][j] = cost[0][j]
            for i in range(1, n_s):
                best = INF; bj = None
                for j in range(n_x):
                    if j >= 1 and dp[i - 1][j - 1] < best: best = dp[i - 1][j - 1]; bj = j - 1
                    if bj is not None: dp[i][j] = best + cost[i][j]; bk[i][j] = bj
            j = min(range(n_x), key=lambda j: dp[n_s - 1][j]); path = [j]
            for i in range(n_s - 1, 0, -1): j = bk[i][j]; path.append(j)
            path.reverse()
            for d, j in zip(sy, path): d['note'] = L[j][0]
        else:
            issues.append((gm, part, f'heads {len(X)} notes {len(L)} syll {len(sy)}'))
            cand = [l for l in L if not l[2]] or L
            for i, d in enumerate(sy): d['note'] = cand[min(i, len(cand) - 1)][0] if cand else None; d['fallback'] = True
        stream[part].extend(sy)
# syllabic
for part, sy in stream.items():
    for i, d in enumerate(sy):
        prev_hy = i > 0 and sy[i - 1].get('hy_next', False) and sy[i - 1]['measure'] is not None
        nxt = d.get('hy_next', False)
        d['syllabic'] = 'middle' if prev_hy and nxt else ('begin' if nxt else ('end' if prev_hy else 'single'))
cnt = collections.Counter()
for part, sy in stream.items():
    for d in sy:
        if d.get('note') is None: continue
        m = M[part][d['measure']]; n = m.findall('note')[d['note']]
        l = sub(n, 'lyric', number='1'); sub(l, 'syllabic', d['syllabic']); sub(l, 'text', d['text'])
        if d.get('extend'): sub(l, 'extend')
        cnt[part] += 1
log.append(f'Lyrics from the PDF text layer: {dict(cnt)} syllables placed; {len(issues)} measure(s) needed a fallback')
json.dump(issues, open('lyric_issues.json', 'w'))

# ---------- 4. chords ----------
CH = re.compile(r'^([A-G])([#b]?)(m|maj|min)?(\d*)(?:\(add(\d)\))?(?:/([A-G])([#b]?))?$')
chords = []
for w in tm:
    if w['kind'] in ('chord', 'text-above') and CH.match(w['text']) and w['stack'] is not None and not re.fullmatch(r'\d', w['text']):
        G = geo[str(w['sheet'])]
        gm = G['offset'] + sum(len(G['systems'][j]['stacks']) for j in range(w['system'])) + w['stack'] + 1
        chords.append((gm, w['text'], w['sheet'], w['system']))
def harmony(txt):
    mm = CH.match(txt); root_, alt, qual, num, add, bass, balt = mm.groups()
    h = E('harmony', placement='above'); r = sub(h, 'root'); sub(r, 'root-step', root_)
    if alt: sub(r, 'root-alter', 1 if alt == '#' else -1)
    if num == '5': kind, t = 'power', '5'
    elif qual == 'm': kind, t = 'minor', 'm'
    else: kind, t = 'major', ''
    if add: t = '(add' + add + ')'
    sub(h, 'kind', kind).set('text', t)
    if bass:
        b = sub(h, 'bass'); sub(b, 'bass-step', bass)
        if balt: sub(b, 'bass-alter', 1 if balt == '#' else -1)
    if add:
        d = sub(h, 'degree'); sub(d, 'degree-value', add); sub(d, 'degree-alter', 0); sub(d, 'degree-type', 'add')
    return h
def sys_has_p1_notes(mn):
    for gm, _, sh, si in chords: pass
    return any(n.find('rest') is None for n in M['P1'][mn].findall('note'))
placed = 0
for gm, txt, sh, si in chords:
    # put on P1 if P1 has notes anywhere in that system's measures, else P2
    G = geo[str(sh)]; base = G['offset'] + sum(len(G['systems'][j]['stacks']) for j in range(si)) + 1
    nst = len(G['systems'][si]['stacks'])
    p1_used = any(n.find('rest') is None for mm in range(base, base + nst) for n in M['P1'][mm].findall('note'))
    tgt = M['P1' if p1_used else 'P2'][gm]
    h = harmony(txt)
    first = tgt.find('note')
    if first is None: tgt.append(h)
    else: tgt.insert(list(tgt).index(first), h)
    placed += 1
log.append(f'Chord symbols from the PDF text layer: {placed}, all on beat 1 (incl. power chords A5/F5/G5/E5 and C(add2)/E)')

json.dump(log, open('cleanup_log.json', 'w'))
tree.write('stage1.musicxml', encoding='utf-8', xml_declaration=True)
print('\n'.join(log)); print('issues', issues)
