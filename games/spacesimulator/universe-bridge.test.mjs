import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { flightCamera } from './yard-camera.mjs';
import { starter } from './yard-blueprint.mjs';
import { createVoyage, performVoyage, restoreVoyage } from './universe-voyage.mjs';
import { bearings, calendar, crossing, guidance, HOME, portraitYaw } from './universe-bearing.mjs';

test('initial orbit frames the sun and Saturn above the flagship on phones and desktops', () => {
  const camera = new PerspectiveCamera(44,1,.08,44000);
  const aim = flightCamera(camera), { flight } = createVoyage();
  for (const [width,height,top,bottom,right] of [[1240,755,210,130,124],[390,844,284,208,8]]) {
    const orbit=HOME.clone().applyAxisAngle(new Vector3(0,1,0),portraitYaw(width/height));
    aim(flight,'orbit',width,height,{top,bottom,right,orbit});
    const {planet,sun,companion} = bearings(camera.aspect);
    assert.ok(Math.abs(planet.x/planet.z)<width/height*.7);
    const project = v => v.multiplyScalar(12500).add(camera.position).project(camera);
    const p=project(planet),s=project(sun),q=project(companion);
    assert.ok(s.x>-.9 && s.x<q.x && q.x<p.x && p.x<.8);
    assert.ok([s,q,p].every(v => v.y>0 && v.y<.8 && Math.abs(v.z)<1));
  }
});

test('guidance only asks for available stations and follows current cargo', () => {
  const v=createVoyage(starter('station'));
  assert.equal(guidance(v,key => key==='navigation').to,'mars');
  const next=guidance(v,() => true);
  assert.equal(next.panel,'genesis');
  performVoyage(v,{op:'genesis',command:next.command});
  assert.equal(guidance(v,() => true).command.op,'mine');
});

test('crossing frame resumes from saved ticks and calendar matches skipped tow', () => {
  const v=createVoyage(starter('station'));
  const leg=performVoyage(v,{op:'depart',to:'mars'});
  assert.equal(leg.drive,'tender');
  assert.equal(crossing(v).scale,1);
  const {ticks,months}=leg;
  v.transit.elapsed=ticks/2;
  v.genesis.month=Math.floor(months/2);
  const resumed=restoreVoyage(JSON.parse(JSON.stringify(v)));
  const mid=crossing(resumed);
  assert.equal(mid.progress,.5);
  assert.equal(mid.stream,1);
  assert.equal(mid.scale,0);
  assert.equal(mid.remaining,9);
  resumed.transit.elapsed=ticks-1;
  assert.equal(crossing(resumed).here,'mars');
  assert.ok(crossing(resumed).scale>.99);
  performVoyage(resumed,{op:'skip'});
  assert.equal(crossing(resumed).stream,0);
  assert.equal(calendar(resumed.genesis.month),calendar(months));
  assert.equal(calendar(12),'Year 02 · Month 01');
});
