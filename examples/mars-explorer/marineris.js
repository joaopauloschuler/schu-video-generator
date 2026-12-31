import * as THREE from 'three';
import { mix, smoothstep } from 'vidgen/music-time';
import { createMars } from 'vidgen/planet-engine';
import { createFlight, createLander, DESCENT_SECONDS } from 'vidgen/planet-flight';
import { advance, MARS_SITES } from 'vidgen/planet-surface';
import { createMarsRover } from 'vidgen/planet-rover';

const touchdown = 10.6, cut = 11.25;
let renderer, camera, scene, mars, flight, lander, rover;

export function load(ctx) {
  renderer = new THREE.WebGLRenderer({canvas: ctx.canvas, logarithmicDepthBuffer: true, antialias: true});
  renderer.setSize(ctx.width, ctx.height, false);
  camera = new THREE.PerspectiveCamera(52, ctx.width / ctx.height, .04, 5e7);
  scene = new THREE.Scene();
  mars = createMars(renderer);
  flight = createFlight(MARS_SITES[0]);
  flight.descend();
  lander = createLander();
  rover = createMarsRover();
  scene.add(mars.object, lander.object, rover.object);
}

function descent(t, pose) {
  const orbit = smoothstep(3.5, 0, t);
  const approach = smoothstep(5.5, 10, t);
  // Begin with the chase camera already alongside the lander, past its map reveal.
  lander.update({...pose, t: Math.max(5.5, pose.t)}, camera, {
    yaw: -.22 + .8 * approach,
    pitch: -.4 * orbit - .10 - .09 * approach,
    zoom: 1.06 + .14 * smoothstep(0, 5, t) - .11 * approach,
  });
  camera.rotateZ(orbit * Math.PI / 2);
  camera.fov = 49 + 8 * orbit - 3 * approach;
  return [-.065 - .215 * orbit, -.025 * approach];
}

function drive(seconds, pose) {
  const reveal = smoothstep(0, 5, seconds);
  const travel = 3 * seconds + .6 * seconds ** 2;
  const path = advance(pose.up, pose.forward, 10 + travel);
  rover.update({...path, travel, speed: 3 + 1.2 * seconds, steer: 0}, camera, {
    yaw: mix(-2.02, -2.46, reveal),
    pitch: mix(.075, -.285, reveal),
    zoom: mix(1, 1.39, reveal),
  });
  lander.parkedView(camera, rover.object.position);
  camera.fov = 46;
  return [.165 - .05 * reveal, .065];
}

export function frame(t, ctx) {
  const seconds = 16 * t / ctx.end;
  // Compress the long middle of the descent, giving orbit and touchdown room.
  const u = Math.min(1, seconds / touchdown);
  const progress = u - .075 * Math.sin(2 * Math.PI * u);
  const pose = flight.sample(mix(3, DESCENT_SECONDS, progress));
  rover.object.visible = seconds >= cut;
  let offset = descent(seconds, pose);
  if (rover.object.visible) offset = drive(seconds - cut, pose);
  const {width, height} = ctx;
  camera.setViewOffset(width, height, width * offset[0], height * offset[1], width, height);
  mars.update(camera, {sun: pose.sun, settle: true});
  renderer.render(scene, camera);
}
