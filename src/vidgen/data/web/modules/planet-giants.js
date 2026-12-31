// A giant's radius marks the one-bar isobar. There is no terrain mesh or contact elevation.
import * as THREE from "three";
import {RADII} from "vidgen/space-air";
import {PRESETS, planet} from "vidgen/space-bodies";
import {spaceSky} from "vidgen/space-sky";
import {latLon} from "vidgen/planet-surface";
import {GIANT_SITES} from "./planet-giant-sites.js";

export const GIANTS = Object.freeze(GIANT_SITES.map(world => {
  const {seed,type,rings} = PRESETS[world.id];
  return Object.freeze({...world,seed,type,rings,radius:RADII[world.id]});
}));

/** Unit-radius spherical globe. Roll the camera, keeping the rings in the true equatorial plane. */
export function giantGlobe(renderer,world) {
  const scene = new THREE.Scene();
  const body = planet(renderer,world.id,{tilt:0, oblateness:0, size:256, light:1.55});
  const stars = spaceSky(renderer,{seed:world.seed,size:128,limit:7,brightness:.67,milkyWay:.45});
  body.fill.color.setRGB(.025,.033,.06);
  scene.add(stars.object,body.object);
  function draw(camera) {
    body.setSun(new THREE.Vector3(-.87,.35,.63).normalize().applyQuaternion(camera.quaternion));
    renderer.render(scene,camera);
  }
  function pick(camera,x,y) {
    const ray = new THREE.Raycaster();
    ray.setFromCamera({x,y},camera);
    const hit = ray.ray.intersectSphere(new THREE.Sphere(new THREE.Vector3(),1),new THREE.Vector3());
    if (!hit) return null;
    const [lat,lon] = latLon(hit.toArray());
    return {id:"pin",name:"Custom entry",lat,lon};
  }
  return {draw,pick,rings:body.rings?.texture};
}
