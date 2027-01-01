import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { smoothstep } from 'vidgen/music-time';
import { ASCENT_SECONDS, orbitFrame } from 'vidgen/planet-flight';
import { surfacePoint } from 'vidgen/planet-engine';
import { latLon } from 'vidgen/planet-surface';
import { inspectFlight } from './yard-flight.mjs';
import { createShip } from './yard-ship.mjs';
import { bounds } from './yard-spatial.mjs';
import { departure, LEG_SECONDS } from './mars-explorer-route.mjs';

/** A separate metre-scale pass keeps tiny Shipyard fittings sharp above a giant's unit globe. */
export function transferView(renderer,drawGlobe,world,site,flight,pad,inbound) {
  const {blueprint} = flight;
  const ship = createShip(blueprint), hull = bounds(blueprint);
  const size = hull.getSize(new THREE.Vector3()), centre = hull.getCenter(new THREE.Vector3());
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(49,1,.04,4096);
  const sun = new THREE.DirectionalLight(0xffedce,3.3);
  const rim = new THREE.DirectionalLight(0x89d4ff,3.8);
  sun.position.set(4,5,3);
  rim.position.set(-2,2,-4);
  scene.add(ship.object,sun,rim,new THREE.HemisphereLight(0xd9ebff,0x9dadcf,1.5));
  const thrust = inspectFlight(flight).grossThrustN;
  const radius = world.climate ? world.radius : 1;
  const globe = new THREE.PerspectiveCamera(49,1,radius === 1 ? .003 : .04,32*radius);
  const origin = pad ? orbitFrame(...latLon(pad.up)) : orbitFrame(site.lat,site.lon);
  const ascent = departure(world,pad);
  const launch = pad ? ASCENT_SECONDS : 0;
  const turn = new THREE.Quaternion();
  let lighting;
  function draw(seconds,width,height,settle) {
    const frame = ascent(seconds);
    const leg = (seconds-launch)/LEG_SECONDS;
    const far = smoothstep(0,1,inbound ? 1-leg : leg);
    const orbit = frame ? smoothstep(.16,.94,seconds/launch) : 1;
    const aspect = width/height, boom = size.length()*2.15/Math.min(1,aspect);
    const side = (inbound ? -1 : 1)*(1-far)*orbit;
    const attitude = new THREE.Quaternion().setFromEuler(new THREE.Euler(
      1.83+.32*orbit, 0, -1.36*orbit, 'ZXY'))
      .multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,0,1),.45+.64*orbit+.42*far));
    const position = centre.clone().negate().applyQuaternion(attitude);
    ship.update({...flight,position:position.toArray(),quaternion:attitude.toArray(),
      elapsed:flight.elapsed+seconds,readings:{thrustN:thrust*(frame ?
        smoothstep(0,.7,seconds) : smoothstep(.88,.2,far)*.67)}});
    // Start just behind the pad, climb through the local horizon and pan past the limb.
    const dx = Math.min(width,height)*.19;
    if (frame) {
      const turn = smoothstep(0,.87,seconds/launch);
      globe.quaternion.copy(frame.rotation);
      globe.rotateZ(.45*(1-turn)).rotateX(1.31*(1-turn));
      globe.position.copy(surfacePoint(frame.up,frame.altitude+size.z/2,world));
      globe.translateZ(boom);
    } else {
      globe.quaternion.copy(origin).multiply(new THREE.Quaternion().setFromAxisAngle(
        new THREE.Vector3(0,1,0), (inbound ? -1 : 1)*far*.42));
      globe.position.set(0,0,radius*(3.2+far**2*20)).applyQuaternion(globe.quaternion);
    }
    globe.setViewOffset(width,height,(inbound ? -1 : 1)*orbit*dx*(1+far),0,width,height);
    const backdrop = drawGlobe(globe,seconds,settle);
    if (backdrop?.environment) {
      scene.environment = backdrop.environment;
      turn.setFromEuler(backdrop.environmentRotation).premultiply(globe.quaternion.clone().invert());
      scene.environmentRotation.setFromQuaternion(turn);
    } else lighting ??= rigEnvironment(renderer,scene);
    camera.position.z = boom;
    camera.setViewOffset(width,height,-side*dx,0,width,height);
    renderer.autoClear = false;
    renderer.clearDepth();
    renderer.render(scene,camera);
    renderer.autoClear = true;
    return frame;
  }
  return {draw,launch,dispose() { lighting?.dispose(); ship.dispose(); }};
}
