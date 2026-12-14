// Pure local market calculations. No network, DOM, account or game access.
export const DAY=86400;
const MAX=10**12;
export const metric=value=>Number.isSafeInteger(value)&&value>=0&&value<=MAX?value:null;
export const quote=value=>value?.state==='price'&&metric(value.price)>0?value.price:null;

// Group real observations without interpolating. Duplicates with conflicting
// values remain visible, and cannot be selected as delta endpoints.
export function observations(rows,{positive=false}={}){
  const map=new Map();
  for(const row of Array.isArray(rows)?rows:[]){
    if(!Array.isArray(row)||row.length!==2)continue;
    const [at,value]=row;
    if(!Number.isSafeInteger(at)||at<1325376000||metric(value)===null||(positive&&value===0))continue;
    if(!map.has(at))map.set(at,new Set());
    map.get(at).add(value);
  }
  return [...map.entries()].sort((a,b)=>a[0]-b[0]).map(([at,values])=>({at,values:[...values].sort((a,b)=>a-b)}));
}

// Deltas compare the first and last observed points in the selected interval.
// A period trend uses explicit endpoint tolerance, never a fabricated value.
export function intervalChange(rows,from,to,{positive=false,tolerance=null}={}){
  if(!Number.isFinite(from)||!Number.isFinite(to)||from>=to)return null;
  const points=observations(rows,{positive}).filter(p=>p.at>=from&&p.at<=to);
  if(points.length<2)return null;
  const a=points[0],b=points.at(-1);
  if(a.values.length!==1||b.values.length!==1)return null;
  if(tolerance!==null&&(!Number.isFinite(tolerance)||tolerance<0||a.at-from>tolerance||to-b.at>tolerance))return null;
  const start=a.values[0],end=b.values[0],change=end-start;
  return {start,end,from:a.at,to:b.at,change,percent:start===0?null:change/start*100,direction:change>0?'up':change<0?'down':'flat'};
}

// Only connect observed, non-conflicting samples. Cap number of emitted
// points and split long gaps; downsampling does not create new samples.
export function sparkSegments(rows,from,to,{positive=true,maxPoints=64,maxGap=14*DAY}={}){
  if(!Number.isInteger(maxPoints)||maxPoints<2||maxPoints>256)return [];
  const groups=observations(rows,{positive}).filter(p=>p.at>=from&&p.at<=to);
  const segments=[];let segment=[];
  for(const p of groups){
    if(p.values.length!==1){if(segment.length)segments.push(segment);segment=[];continue;}
    if(segment.length&&p.at-segment.at(-1)[0]>maxGap){segments.push(segment);segment=[];}
    segment.push([p.at,p.values[0]]);
  }
  if(segment.length)segments.push(segment);
  const total=segments.reduce((n,s)=>n+s.length,0);
  if(total<=maxPoints)return segments;
  // Avoid joining across gaps, preserve actual endpoints for each surviving segment.
  const retained=segments.slice(-Math.floor(maxPoints/2));
  let budget=maxPoints;
  const out=[];
  for(let i=retained.length-1;i>=0;i--){
    const s=retained[i],allow=Math.min(s.length,Math.max(1,Math.floor(budget/(i+1))));
    if(allow<2){out.unshift([s.at(-1)]);budget--;continue;}
    out.unshift(Array.from({length:allow},(_,j)=>s[Math.round(j*(s.length-1)/(allow-1))]));
    budget-=allow;
  }
  return out;
}

export function inBounds(value,low=null,high=null){
  if(low===null&&high===null)return true;
  const n=metric(value);
  if(n===null)return false;
  return (low===null||n>=low)&&(high===null||n<=high);
}
export function matchesMarket(value,trend,filters){
  if(!inBounds(quote(value),filters.minPrice??null,filters.maxPrice??null))return false;
  if(!inBounds(value?.listings,filters.minListings??null,filters.maxListings??null))return false;
  if(!inBounds(value?.quantity,filters.minUnits??null,filters.maxUnits??null))return false;
  if(filters.direction&&filters.direction!=='all'&&trend?.direction!==filters.direction)return false;
  return true;
}

export function sortMetric(value,trend,sort){
  switch(sort){
    case 'low':case 'high':return quote(value);
    case 'listings':return metric(value?.listings);
    case 'units':case 'lowSupply':return metric(value?.quantity);
    case 'rising':case 'falling':return Number.isFinite(trend?.percent)?trend.percent:null;
    case 'biggest':return Number.isFinite(trend?.percent)?Math.abs(trend.percent):null;
    default:return null;
  }
}
export function compareMarket(a,b,ta,tb,sort){
  const x=sortMetric(a,ta,sort),y=sortMetric(b,tb,sort);
  if(x===null||y===null)return x===y?0:x===null?1:-1;
  return ['low','lowSupply','falling'].includes(sort)?x-y:y-x;
}

// One local manually-entered acquisition lot. Keep inventory and holdings
// separate. Refuse unsafe integer arithmetic; a missing quote is not zero P&L.
export function holdingEstimate(quantity,unitCost,value){
  if(metric(quantity)===null||quantity===0||metric(unitCost)===null||unitCost===0)throw new RangeError('invalid acquisition');
  const cost=quantity*unitCost;
  if(!Number.isSafeInteger(cost))throw new RangeError('cost exceeds safe integer');
  const price=quote(value);
  if(price===null)return {cost,estimatedValue:null,change:null,percent:null,stale:null};
  const estimatedValue=quantity*price;
  if(!Number.isSafeInteger(estimatedValue))throw new RangeError('valuation exceeds safe integer');
  const change=estimatedValue-cost;
  return {cost,estimatedValue,change,percent:change/cost*100,stale:value.observation_state!=='observed'};
}
