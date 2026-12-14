// Community-documented UTC cycle; validate against the game client in owner review.
export function gameClock(ms) {
  const seconds=((Math.floor(ms/1000)%21600)+21600)%21600*4;
  const hour=Math.floor(seconds/3600), minute=Math.floor(seconds%3600/60);
  const phase=hour<4||hour>=21?'night':hour<11?'morning':'day';
  const next=phase==='night'?'morning':phase==='morning'?'day':'night';
  const boundary=phase==='night'?(hour>=21?28:4):phase==='morning'?11:21;
  return {hour,minute,phase,next,left:Math.ceil((boundary*3600-seconds)/4),
    season:['spring','summer','autumn','winter'][new Date(ms).getUTCMonth()%4]};
}
export const pad=n=>String(n).padStart(2,'0');
export const hms=n=>pad(Math.floor(n/3600))+':'+pad(Math.floor(n%3600/60))+':'+pad(n%60);
export function activeReports(snapshot,now) {
  return (snapshot?.current||[]).filter(r=>!r.is_test&&['alpha','swarm'].includes(r.kind)&&
    r.status?.state==='recent'&&Date.parse(r.status.ends_at)>now);
}
export function timeLeft(r,now) {
  const seconds=Math.max(0,Math.ceil((Date.parse(r.status.ends_at)-now)/1000));
  const fraction=Math.min(1,seconds/(60*r.status.duration_min));
  return {seconds,fraction,urgency:fraction>.5?'green':fraction>.2?'orange':'red'};
}

// A report never changes identity underneath a pointer or keyboard focus.
// Reduced motion includes the OS preference, not only the in-app switch.
export function shouldRotateReports({individual,hover,focused,reduceMotion,count,elapsed}) {
  return !individual&&!hover&&!focused&&!reduceMotion&&count>1&&elapsed>=5000;
}
