import assert from 'node:assert/strict';
import {gameClock,activeReports,timeLeft,hms,shouldRotateReports} from '../ui/js/workspace-time.js';
const base=Date.parse('2026-12-10T00:00:00Z');
assert.equal(gameClock(base).hour,0);
assert.equal(gameClock(base+3600000).phase,'morning');
assert.equal(gameClock(base+9900000).phase,'day');
assert.equal(gameClock(base+18900000).phase,'night');
assert.equal(gameClock(base+21600000).hour,0);
assert.equal(gameClock(base+(20*3600+7*60)*250).left,795);
assert.equal(hms(795),'00:13:15');
const rows=[{id:'a',kind:'alpha',status:{state:'recent',ends_at:new Date(base+48*60000).toISOString(),duration_min:75}},
{id:'s1',kind:'swarm',status:{state:'recent',ends_at:new Date(base+8*60000).toISOString(),duration_min:20}},
{id:'s2',kind:'swarm',status:{state:'recent',ends_at:new Date(base+2*60000).toISOString(),duration_min:20}}];
assert.equal(activeReports({current:rows},base).length,3);
assert.deepEqual(rows.map(r=>timeLeft(r,base).urgency),['green','orange','red']);
assert.equal(activeReports({current:rows},base+121000).length,2);
assert.equal(activeReports({current:[{...rows[0],is_test:true}]},base).length,0);
console.log('Workspace UTC transitions, independent countdowns and expiry passed');

const rotation={individual:false,hover:false,focused:false,reduceMotion:false,count:3,elapsed:5000};
assert.equal(shouldRotateReports(rotation),true);
for(const key of ['individual','hover','focused','reduceMotion'])assert.equal(shouldRotateReports({...rotation,[key]:true}),false,key);
assert.equal(shouldRotateReports({...rotation,count:1}),false);
assert.equal(shouldRotateReports({...rotation,elapsed:4999}),false);
console.log('Report rotation respects pointer, keyboard focus, motion and individual indicators');
