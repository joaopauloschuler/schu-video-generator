import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";
import {PAD,surfaceHeight} from "../games/spacesimulator/yard-launch.mjs";
import {RUNWAY_Z} from "../games/spacesimulator/yard-glide.mjs";
import {RUNWAY} from "../games/spacesimulator/departure.mjs";

const hook = planetImports();
const {createEarth} = await import("vidgen/planet-network-world");
const {streetClearance} = await import("vidgen/planet-settlements");
const {distance,tangentFrame} = await import("vidgen/planet-surface");
const {dot} = await import("vidgen/space-camera");
hook.deregister();

const world = createEarth(), {network,graph,shipyard} = world;
const hub = network.hub(graph.byId.get("london")), {town} = hub;
const near = (a,b,eps = .00001) => assert.ok(Math.abs(a-b) < eps,`${a} ≈ ${b}`);

test("every London arm and facility can drive to and from the same Shipyard bay",() => {
  assert.equal(town.shipyard,shipyard);
  assert.deepEqual(hub.targets,["city","airport","spaceport","shipyard"]);
  assert.equal(network.hub(graph.byId.get("paris")).route("city","shipyard"),undefined);
  const links = graph.adjacency.get("london").map(link => link.edge);
  for (const target of [...links,"city","airport","spaceport","shipyard"]) {
    const entry = hub.route(target,"shipyard"), exit = hub.route("shipyard",target);
    const parked = entry.sample(entry.length), start = exit.sample(0);
    near(distance(parked.up,start.up,world.radius),0);
    near(dot(parked.forward,start.forward),1);
    near(start.height,parked.height);
    const {x,z} = town.local(parked.up);
    near(x,shipyard.parking.x);
    near(z,shipyard.parking.z);
    if (typeof target !== "string") continue;
    const loop = hub.route(target,target);
    for (let m = 0; m < loop.length; m += 7) {
      const a = loop.sample(m), b = loop.sample(m+7);
      assert.equal(streetClearance(world,a.up,b.up),1);
      const {x,z} = town.local(a.up), pad = shipyard.pad;
      assert.ok(Math.hypot(x-pad.x,z-pad.z) > pad.radius+25);
      assert.ok(Math.abs(a.curve) < .18 && Math.abs(a.grade) < .065);
      if (z > 1500) near(a.height-world.height(a.up),.036,.001);
    }
  }
  for (const {x,z} of [shipyard.pad,shipyard.hangar])
    assert.ok(streetClearance(world,town.pose(260,1810).up,town.pose(x,z).up) < 1);
});

test("Shipyard flight coordinates meet the graded runway and raised deck",() => {
  const {toEarth,toLocal,pavement} = shipyard;
  const up = p => p.clone().normalize().toArray();
  const start = toEarth([0,0,RUNWAY_Z]), end = toEarth([0,0,RUNWAY_Z-RUNWAY]);
  near(start.distanceTo(end),2000);
  near(dot(end.sub(start).normalize().toArray(),tangentFrame(up(start)).north),1);
  const deck = toEarth([PAD.x,surfaceHeight(PAD.x,PAD.z),PAD.z]);
  const local = town.local(up(deck));
  near(local.x,shipyard.pad.x,.001);
  near(local.z,shipyard.pad.z,.001);
  near(deck.length()-world.radius-world.height(up(deck)),pavement+PAD.height);
  for (const x of [-22,0,22]) {
    let previous;
    for (let d = -200; d <= RUNWAY+400; d += 40) {
      const point = toEarth([x,0,RUNWAY_Z-d]), axis = up(point);
      const ground = world.surface(axis);
      assert.ok(ground.graded && !ground.grass && !ground.forest && !ground.depth);
      near(point.length()-world.radius-ground.height,pavement);
      near(toLocal(point).z,RUNWAY_Z-d);
      if (previous) assert.equal(streetClearance(world,previous,axis),1);
      previous = axis;
    }
  }
});
