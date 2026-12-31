import test from "node:test";
import assert from "node:assert/strict";
import {registerHooks} from "node:module";
import {readFileSync} from "node:fs";

// Exercise the actual game import map, including the lander's bundled Three addon.
const page = new URL("../games/spacesimulator/mars-explorer.html", import.meta.url);
const {imports} = JSON.parse(readFileSync(page, "utf8").split('<script type="importmap">')[1].split("</script>")[0]);
const hook = registerHooks({resolve(name, context, next) {
  const prefix = Object.keys(imports).find(key => key.endsWith("/") && name.startsWith(key));
  const file = imports[name] ?? (prefix && imports[prefix] + name.slice(prefix.length));
  return file ? {shortCircuit: true, url: new URL(file, page).href} : next(name,context);
}});
const THREE = await import("three");
const {createFlight, createLander, orbitFrame, pickSite, DESCENT_SECONDS, ASCENT_SECONDS} =
  await import("vidgen/planet-flight");
const {MARS_RADIUS, MARS_SITES, distance, marsHeight, onGlobe} = await import("vidgen/planet-surface");
const {surfacePoint} = await import("vidgen/planet-engine");
hook.deregister();

const sites = [...MARS_SITES, {lat: 90, lon: 100, heading: 15}, {lat: -90, lon: 180, heading: 0},
  {lat: 34.2, lon: -180, heading: 215}];
const near = (a, b, tolerance = 1e-6) => assert.ok(Math.abs(a-b) < tolerance, `${a} ≈ ${b}`);
const clearance = point => point.length() - MARS_RADIUS - marsHeight(point.clone().normalize().toArray());

test("pin rays intersect the actual relief on a shifted camera and miss open sky", () => {
  const camera = new THREE.PerspectiveCamera(49, 2, .04, 5e7);
  camera.setViewOffset(1200,600,-200,0,1200,600);
  for (const {lat, lon} of sites) {
    const up = onGlobe(lat, lon);
    camera.quaternion.copy(orbitFrame(lat+Math.sign(-lat)*18,lon+24));
    camera.position.set(0,0,1e7).applyQuaternion(camera.quaternion);
    camera.updateMatrixWorld();
    const pin = pickSite(camera,surfacePoint(up).project(camera));
    near(distance(up, onGlobe(pin.lat,pin.lon)), 0, .01);
    assert.equal(pickSite(camera,{x:-.95,y:.95}), null);
  }
});

test("continuous approach and launch meet the original landing point, including both poles", () => {
  for (const site of sites) {
    const flight = createFlight(site);
    const start = orbitFrame(28,-14);
    flight.descend(start, 1e7);
    near(flight.sample().rotation.angleTo(start), 0);
    let last = flight.sample();
    for (let t = .25; t <= DESCENT_SECONDS; t += .25) {
      const frame = flight.sample(t);
      assert.ok(frame.altitude >= 0 && frame.altitude <= last.altitude);
      assert.ok(frame.rotation.angleTo(last.rotation) < .41);
      near(frame.sun.length(), 1);
      last = frame;
    }
    flight.step(DESCENT_SECONDS+1);
    assert.equal(flight.mode, "landed");
    const landing = flight.sample();
    near(distance(onGlobe(site.lat, site.lon), landing.up),0);
    near(landing.altitude,0);
    flight.launch();
    near(distance(landing.up, flight.sample().up),0);
    near(flight.sample().altitude,0);
    near(flight.sample(ASCENT_SECONDS).rotation.angleTo(start),0);
    flight.step(ASCENT_SECONDS);
    assert.equal(flight.mode, "orbit");
    assert.equal(flight.sample(), null);
  }
});

test("steering moves the actual touchdown, with a stable tangent at a pole", () => {
  const site = sites[6], flight = createFlight(site);
  flight.descend();
  flight.step(4);
  for (let i = 0; i < 90; i++) flight.step(1/60, {right: 1, forward: .4});
  flight.step(40);
  const frame = flight.sample();
  assert.ok(frame.offset > 100);
  near(frame.offset,distance(onGlobe(site.lat, site.lon), frame.up));
  near(new THREE.Vector3(...frame.forward).dot(new THREE.Vector3(...frame.up)),0);
});

test("the lander casts its shadow away from the sun during final approach", t => {
  const lander = createLander(), flight = createFlight();
  t.after(() => lander.dispose());
  flight.descend();
  const frame = flight.sample(DESCENT_SECONDS - 2);
  lander.update(frame, new THREE.PerspectiveCamera());
  const shadow = lander.object.children.find(child => child.isMesh);
  assert.ok(shadow.visible);
  const {position} = shadow.geometry.attributes;
  const center = new THREE.Vector3().fromBufferAttribute(position, (position.count - 1)/2);
  assert.ok(center.projectOnPlane(new THREE.Vector3(...frame.up)).dot(frame.sun) < 0);
});

test("lander feet meet terrain and the chase camera clears it in portrait and landscape", t => {
  const lander = createLander();
  t.after(() => lander.dispose());
  const camera = new THREE.PerspectiveCamera(49, 1.6, .04, 5e7);
  const craft = lander.object.children.find(child => child.userData.craft).userData.craft;
  for (const site of sites) {
    const flight = createFlight(site);
    flight.descend();
    lander.update(flight.sample(),camera);
    near(camera.position.length(),MARS_RADIUS+6140000);
    for (const aspect of [.48,1.6]) {
      camera.aspect = aspect;
      for (const time of [12, 24, 29, 31, 32]) {
        lander.update(flight.sample(time),camera,{yaw: .6, pitch: -.47});
        assert.ok(clearance(camera.position) >= 1.14);
      }
    }
    craft.object.updateMatrixWorld();
    const pads = [[3.81,0],[-3.81,0],[0,3.81],[0,-3.81]].map(([x,y]) =>
      clearance(craft.object.localToWorld(new THREE.Vector3(x,y,-craft.size.length/2))));
    near(Math.min(...pads),0,.06);
  }
});
