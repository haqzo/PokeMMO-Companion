"""One explicitly authorized development-only Hub contract/mapping check.

No routine CI calls the market API. This command makes at most two bounded
requests, never retries, sends the actual application version, and retains
only a sanitized report and locally derived identity fingerprints.
"""
from __future__ import annotations
import collections
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import time
import unicodedata

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from companion import __version__
from companion.services.dex import load_bundled_items

BASE="https://apis.fiereu.de/pokemmoprices/v1"
SOURCE_REV="a4020e9c82e625fe2ef5a315df5524b45e089c62"
META_URL=f"https://raw.githubusercontent.com/PokeMMO-Tools/pokemmo-hub/{SOURCE_REV}/src/data/pokemmo/item_lookup.json"
META_BLOB="9e86ef122f16af75f01214b7b93bad0977c19904"
UA=f"PokeMMO-Companion/{__version__} (development compatibility check)"
FIELDS=("item_id","tradable","price","listings","quantity","last_updated")
SAMPLES=("Poké Ball","Ultra Ball","Rare Candy","Leppa Berry","Exp. Share","Choice Band","Amulet Coin","Everstone","Power Bracer","Power Belt","Power Lens","Power Band","Power Anklet","Power Weight","Master Ball","Ability Patch")
MAX_BYTES=8*1024*1024

def norm(value):
    if not isinstance(value,str):return ""
    return " ".join(unicodedata.normalize("NFKC",value.replace("\\n"," ")).casefold().split())

def identity(name,description):
    return hashlib.sha256(json.dumps([norm(name),norm(description)],ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()

def bounded_get(url):
    # curl is a QA runner dependency only, not a production client dependency.
    # No -k, redirects, retries, or arbitrary CLI-provided URL.
    assert url in (BASE+"/items/5154",BASE+"/items",META_URL)
    with tempfile.TemporaryDirectory(prefix="hub-contract-") as tmp:
        body=pathlib.Path(tmp)/"body"
        headers=pathlib.Path(tmp)/"headers"
        start=time.monotonic()
        try:
            r=subprocess.run(["curl","--disable","--proto","=https","--connect-timeout","5","--max-time","12",
                "--max-filesize",str(MAX_BYTES),"--silent","--show-error","--user-agent",UA,
                "--header","Accept: application/json","--header","Accept-Encoding: identity",
                "--dump-header",str(headers),"--output",str(body),"--write-out","%{http_code}",url],
                capture_output=True,text=True,timeout=15)
        except subprocess.TimeoutExpired:
            return None,{"status":"deadline","seconds":round(time.monotonic()-start,3)}
        status=r.stdout.strip()
        info={"http_status":int(status) if status.isdigit() else None,"curl_exit":r.returncode,
              "seconds":round(time.monotonic()-start,3),"bytes":body.stat().st_size if body.exists() else 0}
        if headers.exists():
            safe={}
            for line in headers.read_text(encoding="utf-8",errors="replace").splitlines():
                key,sep,val=line.partition(":")
                if sep and key.lower() in ("content-type","cache-control","retry-after","etag","last-modified"):
                    safe[key.lower()]=val.strip()[:160]
            info["headers"]=safe
        if r.returncode or status!="200" or not body.exists() or info["bytes"]>MAX_BYTES:
            return None,info
        return body.read_bytes(),info

def schema(data):
    rows=data if isinstance(data,list) else [data] if isinstance(data,dict) else []
    types={k:dict(collections.Counter(type(r[k]).__name__ if k in r else "missing" for r in rows if isinstance(r,dict))) for k in FIELDS}
    ids=[r["item_id"] for r in rows if isinstance(r,dict) and type(r.get("item_id")) is int]
    stamp=next((r.get("last_updated") for r in rows if isinstance(r,dict) and isinstance(r.get("last_updated"),(str,int,float)) and not isinstance(r.get("last_updated"),bool)),None)
    return {"shape":type(data).__name__,"rows":len(rows),"field_types":types,"unique_integer_ids":len(set(ids)),
            "duplicate_integer_ids":len(ids)-len(set(ids)),"sample_observation_time":str(stamp)[:100] if stamp is not None else None,
            "fields":sorted({k for r in rows if isinstance(r,dict) for k in r})[:100]}

def mapping_report(catalog,metadata,observations):
    groups=catalog["groups"]
    raw_counts=collections.Counter(r["id"] for g in groups for r in g["records"])
    by_fingerprint=collections.defaultdict(list)
    by_name=collections.defaultdict(list)
    for k,row in metadata.items():
        name=row.get("name",{}).get("en")
        desc=row.get("description",{}).get("en")
        if not (isinstance(name,str) and isinstance(desc,str) and norm(name) and norm(desc)):continue
        by_fingerprint[identity(name,desc)].append(int(k))
        by_name[norm(name)].append(int(k))
    observed={}
    conflicts=set()
    for row in observations or []:
        if not isinstance(row,dict) or type(row.get("item_id")) is not int:continue
        iid=row["item_id"]
        if iid in observed and observed[iid]!=row:conflicts.add(iid)
        observed[iid]=row
    counts=collections.Counter()
    result=[]
    examples=[]
    for g in groups:
        raw={r["id"] for r in g["records"] if type(r.get("id")) is int}
        fingerprint=identity(g["name"],g["desc"])
        semantic=sorted(set(by_fingerprint.get(fingerprint,[])))
        direct=sorted(raw.intersection(semantic))
        eligible=g["category"]!="placeholder" and bool(norm(g["desc"])) and len(direct)==1 and raw_counts[direct[0]]==1
        if eligible:
            pid=direct[0]
            row=observed.get(pid)
            result.append({"provider_id":pid,"raw_id":pid,"identity_sha256":fingerprint})
            counts["verified_raw_id_and_name_description"]+=1
            if row:
                counts["matched_present_in_observation"]+=1
                if pid in conflicts:counts["matched_conflicting_observation"]+=1
                elif row.get("tradable") is False:counts["matched_explicit_nontradable"]+=1
                elif type(row.get("price")) in (int,float) and row["price"]>=0:counts["matched_numeric_nonnegative_price"]+=1
                else:counts["matched_unknown_price"]+=1
            else:counts["matched_absent_from_observation"]+=1
            status="direct_verified"
        elif g["category"]=="placeholder":
            status="placeholder_excluded"
        elif len(direct)>1 or any(raw_counts[k]>1 for k in direct):
            status="ambiguous_raw_id"
        elif len(semantic)==1:
            status="semantic_only_unapproved"
        elif len(semantic)>1:
            status="ambiguous_semantics"
        elif by_name.get(norm(g["name"])):
            status="name_only_unapproved"
        else:status="unmatched"
        if not eligible:counts[status]+=1
        if g["name"] in SAMPLES or "goodie bag" in norm(g["name"]) or "xmas present" in norm(g["name"]):
            examples.append({"local_id":g["id"],"name":g["name"],"raw_ids":sorted(raw),"direct":direct,"semantic_candidates":semantic,
                "same_name_ids":sorted(set(by_name.get(norm(g["name"]),[]))),"status":status})
    return {"total_local_groups":len(groups),"provider_metadata_keys":len(metadata),"unique_observed_ids":len(observed),
            "conflicting_observed_ids":len(conflicts),"counts":dict(counts),"examples":examples},result

def main():
    out=pathlib.Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    report={"application_version":__version__,"user_agent":UA,"provider_source_revision":SOURCE_REV,
            "source_commit":__import__("os").environ.get("GITHUB_SHA","local"),"provider_requests":[],
            "live_contract":"unverified","mapping":"unverified"}
    try:
        # Metadata is a pinned public source, not a call to the market API.
        raw,info=bounded_get(META_URL)
        report["metadata_fetch"]=info
        meta=None
        if raw is not None and hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==META_BLOB:
            meta=json.loads(raw)
        else:report["metadata_error"]="source blob unavailable or digest mismatch"
        observations=[]
        raw,info=bounded_get(BASE+"/items/5154")
        report["provider_requests"].append({"path":"/items/5154",**info})
        if raw is not None:
            try:sample=json.loads(raw)
            except ValueError:sample=None
            report["single_item_schema"]=schema(sample)
            if isinstance(sample,dict) and type(sample.get("item_id")) is int and sample["item_id"]==5154:
                raw,info=bounded_get(BASE+"/items")
                report["provider_requests"].append({"path":"/items",**info})
                if raw is not None:
                    try:bulk=json.loads(raw)
                    except ValueError:bulk=None
                    report["bulk_schema"]=schema(bulk)
                    if isinstance(bulk,list) and bulk and all(isinstance(row,dict) for row in bulk):
                        observations=bulk
                        report["live_contract"]="sample_and_bulk_observed"
                    else:report["live_contract"]="bulk_schema_unexpected"
                else:report["live_contract"]="bulk_request_failed"
            else:report["live_contract"]="single_item_schema_unexpected"
        else:report["live_contract"]="single_item_request_failed"
        catalog=load_bundled_items()
        if catalog and isinstance(meta,dict):
            coverage,rows=mapping_report(catalog,meta,observations)
            report["mapping_coverage"]=coverage
            report["mapping"]="derived_direct_candidates_require_review"
            (out/"mapping-candidates.json").write_text(json.dumps({"schema":1,"source_revision":SOURCE_REV,"rows":rows},indent=2),encoding="utf-8")
    finally:
        (out/"contract-report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="mapping_coverage"},ensure_ascii=False))
        if "mapping_coverage" in report:print(json.dumps({k:v for k,v in report["mapping_coverage"].items() if k!="examples"},ensure_ascii=False))
    if report["live_contract"]!="sample_and_bulk_observed" or report["mapping"]=="unverified":raise SystemExit(1)
if __name__=="__main__":main()
