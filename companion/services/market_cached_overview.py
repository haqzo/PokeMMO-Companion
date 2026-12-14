"""Compact workbench overview from the existing history cache, no network."""
from collections import defaultdict

DAY = 86400

def trend_and_spark(rows, now, days):
    start = now - days*DAY
    groups = defaultdict(set)
    for at, value in rows:
        if start <= at <= now and value > 0:
            groups[at].add(value)
    points = sorted(groups.items())
    if not points:
        return {'trend':None,'spark':[]}
    a,b = points[0],points[-1]
    # Endpoints within a quarter of requested period, capped at one day.
    tolerance = min(DAY,days*DAY//4)
    trend = None
    if len(points)>1 and len(a[1])==len(b[1])==1 and a[0]-start<=tolerance and now-b[0]<=tolerance:
        first,last = next(iter(a[1])),next(iter(b[1]))
        change = last-first
        trend = dict(start=first,end=last,from_at=a[0],to_at=b[0],change=change,percent=change/first*100,direction='up' if change>0 else 'down' if change<0 else 'flat')
    # Bounded sampled actual points. Null separates contradictions/gaps.
    runs=[]; run=[]
    for at,values in points:
        if len(values)!=1 or (run and at-run[-1][0]>14*DAY):
            if run:runs.append(run);run=[]
        if len(values)==1:run.append([at,next(iter(values))])
    if run:runs.append(run)
    runs=runs[-16:]; remaining=64; output=[]
    for index in range(len(runs)-1,-1,-1):
        run=runs[index]; n=min(len(run),max(1,remaining//(index+1)))
        chosen=[run[-1]] if n==1 else [run[round(j*(len(run)-1)/(n-1))] for j in range(n)]
        output.insert(0,chosen);remaining-=n
    return {'trend':trend,'spark':output}

def cached_overview(market,catalog,days):
    mapped=market.mapping.resolve(catalog)
    with market._lock:
        if not market._enabled or market._closed:return {'items':{}}
        now=int(market._clock())
        generation=market.history._generation
        entries={pid:{'fetched_at':row['fetched_at'],'price':list(row['price'])} for pid,row in market.history.entries.items()}
    out={}
    for local,pid in mapped.items():
        if pid in entries:
            row=entries[pid]
            out[str(local)]={**trend_and_spark(row['price'],now,days),'fetched_at':row['fetched_at'],'cached':now-row['fetched_at']>=DAY}
    with market._lock:
        if not market._enabled or market._closed or market.history._generation!=generation:return {'items':{}}
    return {'items':out}
