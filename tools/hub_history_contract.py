"""One explicitly authorized history contract probe; no bulk snapshot or retries."""
import collections,json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from companion import __version__
from companion.services.market import USER_AGENT,MarketError
from companion.tls import live_https_context
from companion.services.market import NoRedirect,decode_json
import urllib.request
def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    now=int(time.time());start=now-14*86400
    url=f"https://apis.fiereu.de/pokemmoprices/v1/graph/items/5154/min?start={start}"
    report={"commit":os.environ.get("GITHUB_SHA"),"user_agent":USER_AGENT,"requests":1,"item_id":5154,"requested_start":start,"status":"failed"}
    try:
        opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=live_https_context()))
        req=urllib.request.Request(url,headers={"User-Agent":USER_AGENT,"Accept":"application/json","Accept-Encoding":"identity"})
        with opener.open(req,timeout=8) as r:
            report["http_status"]=r.status
            assert r.status==200 and r.geturl()==url
            raw=r.read(1024*1024+1)
            assert len(raw)<=1024*1024
        data=decode_json(raw)
        # One diagnosis after the initial 200 with a failed assertion. Keep
        # only field types and aggregate counts, never actual price series.
        report.update(bytes=len(raw),shape=type(data).__name__)
        if isinstance(data,dict):
            report["fields"]=sorted(data)[:30]
            report["field_types"]={k:type(v).__name__ for k,v in data.items() if k in ("data","x","y","item_id","price","last_updated","error")}
            report["contract_issue"]="object_not_series"
            raise ValueError("object_not_series")
        if not isinstance(data,list):
            report["contract_issue"]="unexpected_shape";raise ValueError("unexpected_shape")
        report["rows"]=len(data)
        report["row_types"]=dict(collections.Counter(type(p).__name__ for p in data))
        dicts=[p for p in data if isinstance(p,dict)]
        report["fields"]=sorted({k for p in dicts for k in p})[:30]
        report["x_types"]=dict(collections.Counter(type(p.get("x")).__name__ for p in dicts))
        report["y_types"]=dict(collections.Counter(type(p.get("y")).__name__ for p in dicts))
        def finite(v):return type(v) in (int,float) and math.isfinite(v)
        valid=[p for p in dicts if finite(p.get("x")) and int(p["x"])==p["x"] and finite(p.get("y")) and 0<=p["y"]<=10**12 and int(p["y"])==p["y"] and 1325376000<=p["x"]<=now+300]
        xs=[int(p["x"]) for p in valid]
        report["valid_points"]=len(valid)
        report["duplicate_x"]=len(xs)-len(set(xs))
        if xs:
            report.update(earliest=min(xs),latest=max(xs),within_requested_range=sum(x>=start for x in xs),range_honored=all(x>=start for x in xs))
        if not data:
            report["contract_issue"]="empty_series"
        elif len(valid)!=len(data):
            report["contract_issue"]="invalid_point_schema"
        elif len(set(xs))!=len(xs):
            report["contract_issue"]="duplicate_timestamp"
        elif not report["range_honored"]:
            report["contract_issue"]="range_ignored"
        else:
            report.update(status="passed",timestamp_unit="unix_seconds",value_type="whole_number")
    except Exception as e:
        report["error"]=type(e).__name__
        if hasattr(e,"code"):report["http_status"]=e.code
    finally:
        (out/"report.json").write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
    if report["status"]!="passed":raise SystemExit(1)
if __name__=="__main__":main()
