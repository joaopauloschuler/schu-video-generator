// A giant's radius marks the one-bar isobar. There is no terrain mesh or contact elevation.
import * as THREE from "three";
import {RADII} from "vidgen/space-air";
import {PRESETS, planet} from "vidgen/space-bodies";
import {spaceSky} from "vidgen/space-sky";
import {latLon} from "vidgen/planet-surface";

function giant(name, gravity, temperatureK, scaleKm, windMS, hue, shadow, sites) {
  const id = name.toLowerCase(), {seed,type,rings} = PRESETS[id];
  return Object.freeze({
    id,name,seed,type,rings,gravity,temperatureK,windMS,hue,shadow,
    radius: RADII[id], scaleHeight: 1000*scaleKm,
    sites: sites.map(([name,lat,lon,icon],i) => ({id:'belt-'+i,name,lat,lon,icon})),
  });
}

export const GIANTS = Object.freeze([
  giant("Jupiter",24.79,165,27,129,0xff8852,0x694153,[
    ["Red storm belt",-22,38,"gale"],["Equatorial zone",2,162,"dunes"],["Northern ovals",41,-50,"sea"]]),
  giant("Saturn",10.44,134,54,322,0xffcb79,0x614064,[
    ["Ringside",28,-55,"gale"],["Southern jet",-35,82,"sea"],["Polar vortex",78,-14,"ice"]]),
  giant("Uranus",8.69,76,27,-186,0x74f8ec,0x20516b,[
    ["Methane veil",-32,75,"ice"],["Dawn band",9,162,"rays"],["Polar haze",69,-117,"dunes"]]),
  giant("Neptune",11.15,72,20,-420,0x6e99ff,0x251f64,[
    ["Dark storm belt",-25,32,"gale"],["Supersonic jet",6,-93,"sea"],["South polar clouds",-68,159,"ice"]]),
]);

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
