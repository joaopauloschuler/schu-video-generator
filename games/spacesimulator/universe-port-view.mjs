import * as THREE from 'three';
import { HOME,portraitYaw } from './universe-bearing.mjs';
import { stationAnchor,stationModel } from './universe-station.mjs';
import { ANCHOR } from './universe-ports.mjs';

const {clamp}=THREE.MathUtils;

/** Draw into the exposed region of the bridge canvas while a full-screen panel owns input. */
export function portView(app,world,viewport) {
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(44,1,2,5000);
  const sun=new THREE.DirectionalLight(0xffd299,4.3);
  sun.position.set(-.82,1,.43);
  const rim=new THREE.DirectionalLight(0x91dfff,3.7);
  rim.position.set(.33,-.42,-1);
  const fill=new THREE.DirectionalLight(0xbeeaff,1.85);
  fill.position.set(.51,.08,1);
  const stage=new THREE.Group();
  scene.add(stage,sun,rim,fill,new THREE.HemisphereLight(0xb7e7ff,0x6184bd,1.4));
  const point=new THREE.Vector3(),up=new THREE.Vector3(0,1,0);
  const cable=new THREE.Mesh(new THREE.CylinderGeometry(.85,.85,1,8),new THREE.MeshBasicMaterial({color:0x92eaff}));
  stage.add(cable);
  const orbit={...app.v,here:world};
  let model,last,markers=[],angle=0,drag,lift=false;
  let pitch,yaw,zoom;
  let spinning=!matchMedia('(prefers-reduced-motion: reduce)').matches;
  function home() {
    pitch=lift?-.77:.81;
    yaw=.19;
    zoom=1;
  }
  home();
  function magnify(factor) { zoom=clamp(zoom*factor,.7,2.8); }
  function rotate(x,y) {
    yaw+=x;
    pitch=clamp(pitch+y,-1.55,1.55);
  }
  viewport.onpointerdown=e=>{
    if (e.button || drag || e.target.closest('button')) return;
    drag={id:e.pointerId,x:e.clientX,y:e.clientY};
    viewport.setPointerCapture(e.pointerId);
  };
  viewport.onpointermove=e=>{
    if (drag?.id!==e.pointerId) return;
    rotate((e.clientX-drag.x)*.009,(e.clientY-drag.y)*.009);
    drag.x=e.clientX;
    drag.y=e.clientY;
  };
  viewport.onpointerup=viewport.onpointercancel=viewport.onlostpointercapture=e=>{
    if (e.pointerId===drag?.id) drag=null;
  };
  viewport.onwheel=e=>{
    e.preventDefault();
    magnify(Math.exp(-e.deltaY*.001));
  };
  viewport.onkeydown=e=>{
    const keys={ArrowLeft:[-.13,0],ArrowRight:[.13,0],ArrowUp:[0,-.13],ArrowDown:[0,.13]};
    if (keys[e.key]) rotate(...keys[e.key]);
    else if (e.key==='Home') home();
    else return;
    e.preventDefault();
  };
  function draw(width,height) {
    const now=performance.now()/1000;
    if (spinning && !drag) angle+=Math.min(.1,now-(last??now));
    last=now;
    const rect=viewport.getBoundingClientRect(),w=rect.width,h=rect.height;
    if (!w || !h) return;
    camera.aspect=w/h;
    const slope=Math.tan(camera.fov*Math.PI/360)*Math.min(camera.aspect,1);
    const distance=124/Math.sin(Math.atan(slope));
    camera.position.copy(HOME).applyAxisAngle(up,portraitYaw(w/h)).multiplyScalar(distance);
    camera.zoom=zoom;
    camera.updateProjectionMatrix();
    camera.lookAt(0,0,0);
    stage.quaternion.copy(camera.quaternion);
    stage.rotateZ(-.22);
    stage.rotateX(pitch);
    stage.rotateY(yaw);
    model.turn(angle);
    const {renderer}=app.view;
    try {
      renderer.setViewport(rect.left,height-rect.bottom,w,h);
      app.view.render(orbit,scene,camera,{view:'port'});
    } finally { renderer.setViewport(0,0,width,height); }
    for (const mark of markers) {
      model.marker(Number(mark.dataset.slot),point).project(camera);
      mark.style.left=(.5+.5*point.x)*w+'px';
      mark.style.top=(.5-.5*point.y)*h+'px';
      mark.hidden=Math.abs(point.x)>1 || Math.abs(point.y)>1;
    }
  }
  function update(port,preview,slot,pins) {
    model?.dispose();
    markers=pins;
    if (lift!==(slot>=ANCHOR)) {
      lift=!lift;
      home();
    }
    model=stationModel(port,{preview});
    stage.add(model.object);
    const elevator=port.elevator??(preview?.type==='elevator'?preview:null);
    cable.visible=!!elevator;
    if (elevator) {
      cable.scale.y=7+460*(elevator.progress??1);
      cable.position.copy(stationAnchor(elevator.slot));
      cable.position.y-=cable.scale.y*.5;
    }
  }
  return {
    home,magnify,update,draw,
    spin() { return spinning=!spinning; },
    get spinning() { return spinning; },
    dispose() { model?.dispose(); cable.geometry.dispose(); cable.material.dispose(); },
  };
}
