import test from 'node:test';
import assert from 'node:assert/strict';
import { titanFlightFields } from './titan-flight.mjs';
import { titanHeight, titanWeather } from './titan-world.mjs';
import { titanChase, titanWingAngles } from './titan-chase.mjs';
import { SIDE, titanTerrain } from './titan-terrain.mjs';

const screens = [[1280,800,550,510], [390,844,176,340], [740,330,330,105]];
function chase(f, [width,height,margin,room]) {
  const view = { left: margin, right: margin, centerY: height/2, up: room*.6, down: room*.4 };
  return titanChase(f, titanWeather(f), view, width, height);
}

test('the chase boom, heading and folded wings agree across splashdown and replay', () => {
  const start = { ...titanFlightFields(), heading: 321, altitude: 0 };
  const landing = { ...start, bank: 14, pitch: -6 };
  const boat = { ...start, stage: 'titanSail' };
  for (const screen of screens) {
    const pose = chase(landing, screen);
    assert.deepEqual(pose, chase(boat, screen));
    assert.deepEqual(pose, chase(JSON.parse(JSON.stringify(landing)), screen));
    assert.equal(pose.spread, 0);
    assert.equal(chase({ ...start, altitude: 2, pitch: 12 }, screen).spread, 0);
    const flight = chase({ ...start, altitude: 5600 }, screen);
    assert.equal(flight.spread, 1);
    assert.equal(flight.breakout, 1);
    assert.ok(flight.eye.altitude > 5600);
    const d = Math.hypot(flight.eye.x-start.x, flight.eye.y-start.y);
    assert.ok(9*flight.focal/(d-4) < screen[2]);
    assert.ok(flight.centerY < screen[1]/2 + screen[3]*.4);
  }
  for (let i = 0; i <= 20; i++) {
    const right = titanWingAngles(i/20,1), left = titanWingAngles(i/20,-1);
    assert.equal(left.root,-right.root);
    assert.equal(left.tip,right.tip);
    const joint = 1.24 + 3.15*Math.sin(right.root);
    const tip = joint + 2.95*Math.sin(right.root+right.tip);
    assert.ok(Math.min(joint,tip) > .85);
  }
});

test('the rolling terrain keeps seeded heights, coverage and seams after turns and seeks', () => {
  const grids = titanTerrain(), start = titanFlightFields();
  for (const [x,y] of [[8107,-3510], [8119,-3489], [0,0], [1,1], [-2219,-1804], [8107,-3510]]) {
    let child, area = 0;
    for (const grid of grids) {
      const current = grid.update({ ...start,x,y }, child);
      child = current;
      const { position, coarse, slope, indices, count, step } = grid;
      assert.equal(current.land, position.some((v,i) => i%3 === 1 && v >= 0));
      assert.ok(slope.every(Number.isFinite));
      assert.ok(indices.subarray(0,count).every(i => i < position.length/3));
      area += count/6 * step**2;
      for (let k = 0; k < position.length/3; k += 131) {
        const height = titanHeight(position[3*k],-position[3*k+2],start.titanSeed);
        assert.equal(position[3*k+1], Math.fround(height));
      }
      for (let i = 1; i < SIDE; i += 2) {
        const interpolated = (position[3*(i-1)+1]+position[3*(i+1)+1])/2;
        assert.equal(coarse[2*i],Math.fround(interpolated));
      }
    }
    assert.equal(area,(SIDE*grids.at(-1).step)**2);
  }
});
