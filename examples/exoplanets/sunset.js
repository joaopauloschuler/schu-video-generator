// A ring reveal from orbit, then a westbound drive through the same landscape.
import * as THREE from 'three';
import { generateSystem } from 'vidgen/planet-exoplanets';
import { createPlanet } from 'vidgen/planet-engine';
import { solarSecondsAt } from 'vidgen/planet-environment';
import { advance, headingVector, onGlobe } from 'vidgen/planet-surface';
import { createPlanetRover } from 'vidgen/planet-rover';
import { orbitFrame } from 'vidgen/planet-flight';

const seed = 813, code = 'b', lat = 21, lon = -156;
const world = generateSystem(seed).worlds.find(body => body.code === code);
const up = onGlobe(lat,lon), forward = headingVector(up,270);
let renderer, camera, scene, planet, rover;

export function load(ctx) {
  renderer = new THREE.WebGLRenderer({canvas:ctx.canvas,logarithmicDepthBuffer:true,antialias:true});
  renderer.setSize(ctx.width,ctx.height,false);
  camera = new THREE.PerspectiveCamera(49,ctx.width/ctx.height,.04,32*world.radius);
  scene = new THREE.Scene();
  planet = createPlanet(renderer,world);
  rover = createPlanetRover(world);
  scene.add(planet.object,rover.object);
}

export function frame(t,ctx) {
  const seconds = 9*t/ctx.end;
  const drive = seconds-3;
  rover.object.visible = drive >= 0;
  if (drive < 0) {
    camera.quaternion.copy(orbitFrame(lat,lon+14*drive));
    camera.rotateZ(.24);
    camera.position.set(0,0,world.radius*((world.rings ? 4.5 : 3.1)-drive*.36))
      .applyQuaternion(camera.quaternion);
  } else {
    const travel = drive*5;
    const pose = advance(up,forward,travel,world.radius);
    rover.update({...pose,seconds,travel,speed:5,steer:0},camera,{
      yaw:-.26+.078*drive,pitch:-.2,zoom:1+.04*drive,
    });
  }
  const solarSeconds = solarSecondsAt(world,up,drive < 0 ? 9 : 17.1+.24*drive);
  planet.update(camera,{solarSeconds,seconds,settle:true});
  renderer.render(scene,camera);
}
