import * as THREE from 'three';
import { ORBIT } from './universe-ascent.mjs';
import { ascentLayers } from './universe-ascent-view.mjs';
import { TERMINAL,elevatorPitch } from './universe-elevator.mjs';
import { stationModel,stationAnchor } from './universe-station.mjs';
import { pressureWindow,shipDisplay } from './universe-observation.mjs';
import { cabinArt,both,ink,white,steel,blue,gold,amber,cyan,lamp } from './universe-cabin-art.mjs';

const {lerp,smoothstep}=THREE.MathUtils;

// The radial direction through the chosen socket points aft, towards the car.
// The docking arm hangs from the fixed spindle, clear of all eight rotating spokes.
function berth(app,art,port) {
  const station=stationModel(port),anchor=stationAnchor(port.elevator.slot);
  const hull=shipDisplay(app.view.ship,app.v.flight.blueprint,23,10);
  const arm=art.build('Arrival pier',({box,rod,sign})=>{
    for (const s of both) {
      const x=2+s*5;
      rod(white,[x,21,-28],[x,8,-31],.53);
      rod(blue,[x,17,-27],[x,8,-33],.76);
      box(ink,[1.28,2,12],[x,9,-34]);
      box(gold,[1.4,.86,11],[x,9,-34]);
      for (let i=0;i<5;i++) box(cyan,[.98,.34,.53],[x,7.91,-30-i*2]);
      box(steel,[3,2.6,3],[x,9,-28]);
      box(amber,[2.3,.5,1],[x,9,-26.7]);
    }
    box(blue,[11,2,2],[2,9,-28]);
    sign('Orbital berth',8,1.35,[2,9,-26.94]);
    box(white,[2,2.6,3],[2,7,-36]);
    box(lamp,[2.3,.37,3.4],[2,5.88,-36]);
  });
  hull.rotation.set(.19,-.89,-.06);
  hull.position.set(2,.5,-36);
  const dock=new THREE.Group();
  station.object.rotation.y=-Math.atan2(anchor.x,anchor.z);
  station.object.position.set(2,52,-28);
  dock.add(station.object,hull,arm);
  return {dock,station};
}

// Twin rails with luminous inspection collars sweeping past the glass.
function guideway({box,rod}) {
  for (const s of both) {
    const x=2+s*.13;
    rod(steel,[x,4,-1],[x,-ORBIT,-1],.071);
    rod(cyan,[x-.057,4,-.96],[x-.057,-ORBIT,-.96],.012);
  }
  for (let i=0;i<150;i++) {
    const y=3-24*i;
    box(ink,[.68,.48,.41],[2,y,-1]);
    box(i%5?white:gold,[.73,.15,.44],[2,y,-1]);
    box(i%5?cyan:amber,[.06,.24,.24],[1.63,y,-1]);
  }
}

export function elevatorView(app,city) {
  const {camera}=city,eye=new THREE.PerspectiveCamera(70,1,.12,4300);
  const layers=ascentLayers(app,city,eye,'elevator');
  const art=cabinArt(),window=pressureWindow(art);
  const {dock,station}=berth(app,art,app.city.plan.report.port);
  dock.add(art.build('Cable',guideway));
  const glow=new THREE.PointLight(0x8cdaff,4,5);
  eye.add(window.bay,glow);
  layers.near.add(eye,dock);
  function aim(c,aspect) {
    const lift=c.y-TERMINAL.y,pitch=elevatorPitch(c);
    const narrow=smoothstep(1.25-aspect,0,.84);
    eye.aspect=aspect;
    eye.fov=(66+36*narrow)*c.zoom;
    eye.rotation.set(pitch,c.yaw,0,'YXZ');
    eye.updateProjectionMatrix();
    eye.updateMatrixWorld();
    const half=2.55*Math.tan(eye.fov*Math.PI/360);
    window.bay.scale.set(.885*half*aspect/1.87,.88*half/.94,1);
    window.bay.position.y=.1*window.bay.scale.y;
    dock.position.y=ORBIT-c.y;
    station.turn(app.v.flight.elapsed);
    // Look back over the city along the west approach as the ground falls away.
    camera.aspect=aspect;
    camera.fov=eye.fov;
    camera.position.set(c.x-.63*lift,c.y,c.z-.69*lift);
    camera.rotation.set(pitch,c.yaw-lerp(1.76,2.41,smoothstep(lift,2,60)),0,'YXZ');
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
  }
  return {aim,draw:layers.draw,dispose() {
    station.dispose();
    window.dispose();
    art.dispose();
    layers.dispose();
  }};
}
