#!/usr/bin/env python3
"""
archive_coverage_tally.py

Tally of every in-scope source item by word-count tier and by whether any card
references it (Carlos, 2026-11-28). In scope means Carlos's own words: the
describer sidecars (Facebook posts and comments, LiveJournal posts and
comments, Day One, Google Keep, OhLife, Mailbox) plus the vlog, non-vlog and
Writings sources, whose word counts are measured from the files (Writings from
the Step 0.5 text extraction). Other people's content (LiveJournal comments by
others, OhLife prompt emails, other people's mail) is counted only as "ignored".

Tiers: no words, with words, under 10, under 30, under 50 (cumulative, over items
with words) and 50 or more. "Not referenced" means no card cites the item's
`source-uid:` in its `## Source Files`; card lines that name an item only by
filename or date (no UID) are matched on a second pass by native id / file name,
which is what the BROADER table shows.

Output: tables to the terminal; `--apply` also writes
`Archive Index/coverage_tally_<date>.md`. Read-only otherwise.

Usage:
    python3 "py scripts/archive_coverage_tally.py"
    python3 "py scripts/archive_coverage_tally.py" --apply

Project: Personal Archaeology — Cataloguing
Status: active (new 2026-11-28)
Needs: stdlib only
"""
import argparse
import collections
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ap = argparse.ArgumentParser(description="Word-count tier and card-coverage tally; read-only unless --apply.")
ap.add_argument("--apply", action="store_true", help="also write Archive Index/coverage_tally_<date>.md")
ARGS = ap.parse_args()
OUT_LINES = []


def P(*a):
    line = " ".join(str(x) for x in a)
    print(line)
    OUT_LINES.append(line)


ARC=str(paths.ARCHIVE)+"/"
IDX=str(paths.ARCHIVE_INDEX)+"/"; RAW=str(paths.RAW_SOURCE_DATA)+"/"
src=[json.loads(l) for l in open(IDX+"source_uid_index.jsonl")]
act={s["uid"]:s for s in src if s.get("status")!="missing"}
# ---- cited sets
cited=set(); lines=[]
for dp,_,fs in os.walk(ARC+"Catalog"):
    for f in fs:
        if f.endswith(".md"):
            t=open(os.path.join(dp,f),errors="ignore").read()
            cited|=set(re.findall(r"source-uid:\s*([0-9a-f-]{36})",t))
            m=re.search(r"## Source Files\n(.*?)(?=\n## |\Z)",t,re.S)
            if m:
                for l in m.group(1).splitlines():
                    if l.strip().startswith("-") and "source-uid" not in l: lines.append(l)
by_native=collections.defaultdict(list); by_base=collections.defaultdict(list)
for u,s in act.items():
    for n in s.get("native_ids",[]): by_native[(s["corpus"],str(n).lower())].append(u)
    for l in s["locators"]:
        b=os.path.basename(l.split("#")[0]).lower()
        b=re.sub(r"^p_","",b); b=re.sub(r" (clean|current)(?=\.txt$)","",b)
        by_base[(s["corpus"],b)].append(u)
broad=set(cited)
for l in lines:
    parts=[x.strip().strip("`") for x in l.lstrip("- ").split("|")]
    if len(parts)<2: continue
    ident,prov=parts[0].strip("` "),parts[1].lower()
    corp={"dayone":"dayone","livejournal":"livejournal","vlog":"vlog","gkeep":"gkeep","writings":"writings","ohlife":"ohlife"}.get(prov)
    if not corp: continue
    k=ident.lower()
    for u in by_native.get((corp,k),[]): broad.add(u)
    b=re.sub(r"^p_","",os.path.basename(k)); b=re.sub(r" (clean|current)(?=\.txt$)","",b)
    for u in by_base.get((corp,b),[]): broad.add(u)
    for u in by_base.get((corp,b+".txt"),[]): broad.add(u)
    for u in by_base.get((corp,b+".html"),[]): broad.add(u)
# ---- word counts per item
items=[]  # (source, uid, words or None)
def add_sidecar(label,fn):
    for l in open(IDX+fn):
        r=json.loads(l); items.append((label,r["uid"],r["facets"]["word_count"]))
for label,fn in [("Facebook posts","facebook_post_descriptions.jsonl"),("Facebook comments (own)","facebook_comment_descriptions.jsonl"),
  ("LiveJournal posts","lj_post_descriptions.jsonl"),("LiveJournal comments (own)","lj_comment_descriptions.jsonl"),
  ("Day One","dayone_entry_descriptions.jsonl"),("Google Keep","gkeep_note_descriptions.jsonl"),
  ("OhLife (own entries)","ohlife_entry_descriptions.jsonl"),("Mailbox (own sent)","mailbox_message_descriptions.jsonl")]:
    add_sidecar(label,fn)
def words_file(p):
    try: return len(open(p,encoding="utf-8",errors="replace").read().split())
    except Exception: return None
for u,s in act.items():
    if s["corpus"]=="vlog": items.append(("Vlog transcripts",u,words_file(RAW+s["locators"][0])))
    if s["corpus"]=="nonvlog": items.append(("Non-vlog transcripts",u,words_file(RAW+s["locators"][0])))
cand={}
for l in open(IDX+"writings_step0_5_candidates.jsonl"):
    r=json.loads(l); cand[r["relative_path"]]=r["word_count"]
for u,s in act.items():
    if s["corpus"]=="writings":
        rel=s["locators"][0].split("Writings/",1)[-1]
        items.append(("Writings",u,cand.get(rel)))
ignored=collections.Counter()
described={u for _,u,_ in items}
for u,s in act.items():
    if u not in described and s["corpus"]!="misc": ignored[s["corpus"]]+=1
def bucket(w):
    return None if w is None else w
order=["Facebook posts","Facebook comments (own)","LiveJournal posts","LiveJournal comments (own)","Day One","Google Keep","OhLife (own entries)","Mailbox (own sent)","Vlog transcripts","Non-vlog transcripts","Writings"]
def stats(rows,cset):
    tot=len(rows); known=[(u,w) for _,u,w in rows if w is not None]; unk=[(u) for _,u,w in rows if w is None]
    wz=[(u,w) for u,w in known if w==0]; ww=[(u,w) for u,w in known if w>0]
    def cnt(pred): s=[u for u,w in ww if pred(w)]; return len(s), sum(u not in cset for u in s)
    return {"total":(tot,sum(u not in cset for _,u,_ in rows)),"unknown":(len(unk),sum(u not in cset for u in unk)),
      "zero":(len(wz),sum(u not in cset for u,_ in wz)),"with":(len(ww),sum(u not in cset for u,_ in ww)),
      "<10":cnt(lambda w:w<10),"<30":cnt(lambda w:w<30),"<50":cnt(lambda w:w<50),"50+":cnt(lambda w:w>=50)}
for name,cset in (("BY SOURCE-UID",cited),("BROADER (incl. filename/id citations)",broad)):
    P("\n=====",name)
    P(f"{'source':28s} {'total':>14s} {'no-words':>12s} {'with words':>14s} {'<10':>12s} {'<30':>12s} {'<50':>12s} {'50+':>14s}")
    agg=collections.defaultdict(lambda:[0,0])
    for lab in order+["ALL"]:
        rows=items if lab=="ALL" else [i for i in items if i[0]==lab]
        S=stats(rows,cset)
        z=(S["zero"][0]+S["unknown"][0], S["zero"][1]+S["unknown"][1])
        f=lambda t:f"{t[0]:,}/{t[1]:,}"
        P(f"{lab:28s} {f(S['total']):>14s} {f(z):>12s} {f(S['with']):>14s} {f(S['<10']):>12s} {f(S['<30']):>12s} {f(S['<50']):>12s} {f(S['50+']):>14s}")
    P("(each cell: items / of which not cited by any card)")
P("\nunknown word count by source:",dict(collections.Counter(l for l,_,w in items if w is None)))
P("ignored (other people's content):",dict(ignored),"sum",sum(ignored.values()),"| index active",len(act),"| in scope",len(items))

if ARGS.apply:
    out = paths.ARCHIVE_INDEX / f"coverage_tally_{date.today().isoformat()}.md"
    out.write_text("# Archive coverage tally, " + date.today().isoformat() + "\n\n```\n" + "\n".join(OUT_LINES) + "\n```\n", encoding="utf-8")
    print(f"\nWrote {out}")
