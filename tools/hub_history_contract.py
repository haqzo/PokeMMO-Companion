"""One explicitly authorized history contract probe; no bulk snapshot or retries."""
import collections,json,os,sys,time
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
        assert isinstance(data,list) and data
        assert all(isinstance(p,dict) and type(p.get("x")) is int and type(p.get("y")) is int and 0<=p["y"]<=10**12 and 1325376000<=p["x"]<=now+300 for p in data)
        xs=[p["x"] for p in data]
        assert len(set(xs))==len(xs)
        report.update(status="passed",bytes=len(raw),rows=len(data),earliest=min(xs),latest=max(xs),within_requested_range=sum(x>=start for x in xs),range_honored=all(x>=start for x in xs),timestamp_unit="unix_seconds",value_type="integer",fields=sorted({k for p in data for k in p}))
    except Exception as e:
        report["error"]=type(e).__name__
        if hasattr(e,"code"):report["http_status"]=e.code
    finally:
        (out/"report.json").write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
    if report["status"]!="passed":raise SystemExit(1)
if __name__=="__main__":main()
