"""One explicitly dispatched real production-client request; sanitized evidence."""
from pathlib import Path
import collections,json,os,sys,time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from companion import __version__
from companion.services.market import fetch_snapshot,normalize_snapshot,MarketError,USER_AGENT
from companion.services.market_mapping import HubIdentityMap
from companion.services.dex import load_bundled_items

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    report={"version":__version__,"user_agent":USER_AGENT,"platform":sys.platform,
            "commit":os.environ.get("GITHUB_SHA","local"),"market_requests":1,"status":"failed"}
    try:
        raw=fetch_snapshot()
        rows=normalize_snapshot(raw,time.time())
        mapping=HubIdentityMap().resolve(load_bundled_items())
        stamps=[r.get("last_updated") for r in raw if isinstance(r.get("last_updated"),list)]
        samples=[]
        for value in stamps:
            if len(value)<=12 and all(type(x) is int for x in value) and value not in samples:samples.append(value)
            if len(samples)==3:break
        present=[rows[i] for i in mapping.values() if i in rows]
        priced=[r for r in present if r["tradable"] is True and r["price"] and r["quantity"]!=0 and r["listings"]!=0]
        report.update(status="passed",provider_rows=len(rows),mapped_groups=len(mapping),mapped_present=len(present),
            mapped_valid_reference_prices=len(priced),mapped_nontradable=sum(r["tradable"] is False for r in present),
            timestamp_array_lengths=dict(collections.Counter(len(x) for x in stamps)),timestamp_array_examples=samples,
            normalized_observations=sum(r["last_updated"] is not None for r in rows.values()),
            representative={str(i):{"present":i in rows,"valid_price":bool(i in rows and rows[i]["tradable"] is True and rows[i]["price"] and rows[i]["quantity"]!=0 and rows[i]["listings"]!=0)}
                            for i in (5154,5004,5223,5229,5289,5290,5291,5292,5293,5294,1020,1122,1588,5050)})
    except MarketError as exc:report["error"]=exc.code
    finally:
        report["elapsed_seconds"]=round(time.monotonic()-start,3)
        (out/"live-report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(json.dumps(report),flush=True)
    if report["status"]!="passed":raise SystemExit(1)
if __name__=="__main__":main()
