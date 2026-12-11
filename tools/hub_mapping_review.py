"""Offline review of Hub provider IDs against the exact shipped reference.

The public bundled catalog intentionally excludes item description prose.
Review raw IDs AND exact normalized names across both namespaces; do not
copy provider metadata, select a legacy alias, or match by name alone.
This tool makes NO market API requests.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from pathlib import Path
import hashlib,json,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from companion.config import BUNDLED_DATA_DIR
from companion.services.dex import load_bundled_items
from hub_contract_probe import META_URL,META_BLOB,SOURCE_REV,bounded_get,norm,SAMPLES

def review(catalog,metadata):
    groups=catalog["groups"]
    name_counts=Counter(norm(g.get("name")) for g in groups)
    raw_counts=Counter(i for g in groups for i in {r["id"] for r in g["records"] if type(r.get("id")) is int})
    names={int(k):norm(v.get("name",{}).get("en")) for k,v in metadata.items() if isinstance(v,dict)}
    overlap=set()
    exact=set()
    mismatched=set()
    counts=Counter()
    approved=[]
    examples=[]
    for g in groups:
        label=norm(g.get("name"))
        raw=sorted({r["id"] for r in g["records"] if type(r.get("id")) is int})
        common=[i for i in raw if i in names]
        good=[i for i in common if label and names[i]==label]
        bad=[i for i in common if names[i]!=label]
        overlap.update(common)
        exact.update(good)
        mismatched.update(bad)
        if g.get("category")=="placeholder" or not label:
            state="placeholder"
        elif not good:
            state="conflicting_raw_name" if bad else "no_direct_match"
        elif len(good)>1 or any(raw_counts[i]!=1 for i in common):
            state="ambiguous_raw_id"
        elif bad:
            state="conflicting_group_alias"
        elif name_counts[label]!=1:
            state="duplicate_local_name"
        else:
            state="unique_raw_id_and_exact_name"
            approved.append(good[0])
        counts[state]+=1
        if g.get("name") in SAMPLES or "goodie bag" in label or "xmas present" in label or (bad and len([e for e in examples if e["status"].startswith("conflicting")])<15):
            examples.append({"local_id":g["id"],"name":g.get("name"),"raw_ids":raw,"exact_provider_ids":good,"conflicting_provider_ids":bad,
                             "conflicting_provider_names":{str(i):names[i] for i in bad},"status":state})
    assert len(approved)==len(set(approved)), "provider ID assigned to two groups"
    return {"total_local_groups":len(groups),"unique_local_raw_ids":len(raw_counts),"provider_metadata_keys":len(names),
            "raw_id_overlap":len(overlap),"exact_name_raw_ids":len(exact),"mismatched_name_raw_ids":len(mismatched),
            "counts":dict(counts),"examples":examples},sorted(approved)

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    data,info=bounded_get(META_URL)
    if data is None or hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=META_BLOB:raise SystemExit("Pinned metadata unavailable or digest mismatch")
    catalog=load_bundled_items()
    if not catalog:raise SystemExit("Bundled item catalog unavailable")
    coverage,ids=review(catalog,json.loads(data))
    reference_sha=hashlib.sha256((BUNDLED_DATA_DIR/"reference"/"items.json.gz").read_bytes()).hexdigest()
    report={"provider_source_revision":SOURCE_REV,"reference_sha256":reference_sha,"market_requests":0,
            "source_commit":__import__("os").environ.get("GITHUB_SHA","local"),**coverage}
    (out/"mapping-review.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    (out/"candidate-ids.json").write_text(json.dumps({"schema":1,"provider_source_revision":SOURCE_REV,"reference_sha256":reference_sha,"raw_ids":ids},separators=(",",":")),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="examples"}))
    print("Candidate IDs require developer review before any production price is shown.")
if __name__=="__main__":main()
