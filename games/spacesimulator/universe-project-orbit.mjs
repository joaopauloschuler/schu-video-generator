import { MathUtils } from 'three';
import { button } from './yard-ui.mjs';
import { block,toggle } from './universe-colony-ui.mjs';

export function cameraTools(view,label='Spin') {
  const spin=toggle(label,view.spinning,()=>spin.setAttribute('aria-pressed',String(view.spin())));
  spin.title='Toggle motion in this view';
  return block('port-camera',spin,
    button('',()=>view.magnify(1.23),'plus','Zoom in'),
    button('',()=>view.magnify(1/1.23),'minus','Zoom out'),
    button('',view.home,'focus','Reset view (Home)'));
}

/** Model rotation, zoom and a clipped region of the shared bridge canvas. */
export function projectOrbit(viewport,renderer,homePitch) {
  const {clamp}=MathUtils;
  let last,angle=0,drag;
  let pitch,yaw,zoom;
  let spinning=!matchMedia('(prefers-reduced-motion: reduce)').matches;
  function home() {
    pitch=homePitch();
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
  function draw(width,height,render) {
    const now=performance.now()/1000;
    if (spinning && !drag) angle+=Math.min(.1,now-(last??now));
    last=now;
    const rect=viewport.getBoundingClientRect(),w=rect.width,h=rect.height;
    if (!w || !h) return;

    try {
      renderer.setViewport(rect.left,height-rect.bottom,w,h);
      render({w,h,angle,pitch,yaw,zoom});
    } finally { renderer.setViewport(0,0,width,height); }
  }
  return {
    home,magnify,draw,
    spin() { return spinning=!spinning; },
    get spinning() { return spinning; },
  };
}
