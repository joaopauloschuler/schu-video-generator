import { Raycaster, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { button, download, el, node } from './yard-ui.mjs';
import { discovery, evolution, PIGMENTS, THUMB_LIMIT } from './universe-journal.mjs';

function visible(object) {
  for (let o=object;o;o=o.parent) if (!o.visible) return false;
  return true;
}

function blocked(scene,subject,origin,distance) {
  if (scene.obstructed?.(subject,origin)) return true;
  const obstacles=scene.obstacles?.filter(visible)??[];
  for (const other of scene.subjects) {
    if (other!==subject && other.object && visible(other.object)) obstacles.push(other.object);
  }
  if (!obstacles.length) return false;
  const direction=subject.position.clone().sub(origin).normalize();
  const ray=new Raycaster(origin,direction,.02,distance-.3*subject.radius);
  // Camera-facing sprites are lamp halos, not part of the solid hull.
  ray.camera=scene.camera;
  return ray.intersectObjects(obstacles).some(hit=>!hit.object.isSprite && visible(hit.object));
}

/** World-space subject centres and radii in metres. A tracked subject takes priority over centre focus. */
export function scan(scene) {
  const {camera,subjects,target}=scene;
  const origin=camera.getWorldPosition(new Vector3());
  const point=new Vector3();
  let focus,score=Infinity;
  for (const subject of target?[target]:subjects) {
    if (!subject.position || subject.object && !visible(subject.object)) continue;
    point.copy(subject.position).project(camera);
    const {x,y,z}=point;
    if (!(Math.abs(z)<1 && Math.abs(x)<.78 && Math.abs(y)<.66)) continue;
    const offset=Math.hypot(x,y);
    if (offset>=score) continue;
    const distance=origin.distanceTo(subject.position);
    const near=subject.radius*1.15, far=subject.reach??subject.radius*12;
    const reason=distance<near?'Back away':distance>far?'Move closer':
      blocked(scene,subject,origin,distance)?'View blocked':'';
    const rank=offset+(reason?2:0);
    if (rank>=score) continue;
    focus={subject,x,y,reason,range:Math.round(distance)};
    score=rank;
  }
  return focus??{reason:scene.guide??'Aim at wildlife'};
}

function thumbnail(image) {
  const canvas=node('canvas');
  const ctx=canvas.getContext('2d',{alpha:false});
  for (const size of [352,256,160,88]) {
    const scale=Math.min(1,size/Math.max(image.width,image.height));
    canvas.width=Math.max(1,Math.round(image.width*scale));
    canvas.height=Math.max(1,Math.round(image.height*scale));
    ctx.imageSmoothingQuality='high';
    ctx.drawImage(image,0,0,canvas.width,canvas.height);
    const thumb=canvas.toDataURL('image/jpeg',.78);
    if (thumb.length<=THUMB_LIMIT) return thumb;
  }
  throw new Error('Could not create the field thumbnail.');
}

function retainImage(app) {
  const source=app.view.canvas;
  const image=node('canvas');
  image.width=source.width;
  image.height=source.height;
  image.getContext('2d',{alpha:false}).drawImage(source,0,0);
  const thumb=thumbnail(image);
  return {
    image,thumb,
    save(name) {
      image.toBlob(blob=>{
        if (blob) download(blob,name,'png');
        else app.notice('The device could not export this photo.',true);
      });
    },
  };
}

/** Install once. Each field mode mounts its shutter beside its existing controls. */
export function installSurvey(app) {
  const focus=node('div');
  focus.id='fieldFocus';
  const camera=button('Photo',request,'camera','Take a field photo (C)');
  camera.id='fieldPhoto';
  const readout=node('small');
  const info=node('div');
  info.append(camera,readout);
  info.id='fieldCamera';
  let source,pending=false,next=0,last;
  function detach() {
    pending=false;
    source=null;
    info.remove();
    focus.remove();
  }
  function mount(options) {
    detach();
    source={...options,mode:app.mode};
    next=0;
    source.host.append(info);
    el('modeHUD').append(focus);
    focus.hidden=true;
    return detach;
  }
  function request() {
    if (source && !app.blocked) pending=true;
  }
  document.addEventListener('keydown',e=>{
    if (e.code!=='KeyC' || !source || app.blocked || e.repeat || e.defaultPrevented ||
        e.altKey || e.metaKey || e.ctrlKey || e.isComposing ||
        e.target.closest('dialog,select,input,textarea,[contenteditable]')) return;
    e.preventDefault();
    request();
  });

  function record({subject,range},scene) {
    const shot=retainImage(app);
    const {lineage,kind,stage,behavior,pressure=0}=subject;
    const {location}=scene;
    const photo={stage,behavior,location:subject.location??location,pressure,range,thumb:shot.thumb};
    const first=!discovery(app.v,lineage);
    if (app.act('sighting',{lineage,kind,photo})) {
      last={...shot,photo:discovery(app.v,lineage).photos.at(-1)};
      app.open('journal',{lineage,first});
    } else shot.save(kind);
  }
  app.on('mode',mode=>{if (source && source.mode!==mode) detach();});
  app.on('replace',()=>{last=null;detach();});
  app.on('frame',({width,height})=>{
    if (!pending) return;
    if (app.blocked) {pending=false;return;}
    // Render this shutter frame at print resolution. The normal viewport restores itself next frame.
    const ratio=Math.min(2560/Math.max(width,height),Math.sqrt(2500000/(width*height)));
    app.view.renderer.setDrawingBufferSize(width,height,ratio);
  });
  app.on('afterDraw',()=>{
    if (!source || app.blocked || !pending && performance.now()<next) return;
    const capture=pending;
    pending=false;
    next=performance.now()+125;
    const scene=source.frame();
    const {x,y,reason,subject,range}=scan(scene);
    camera.dataset.ready=String(!reason);
    focus.hidden=!!reason;
    let label=reason;
    if (!reason) {
      const t=evolution(subject.lineage,app.v.genesis.month,subject.pressure);
      const entry=discovery(app.v,subject.lineage);
      label=entry?.studied?entry.name:PIGMENTS[t.pigment]+' · '+t.bands+' bands';
      focus.style.left=(x+1)*50+'%';
      focus.style.top=(1-y)*50+'%';
    }
    readout.textContent=label;
    if (!capture) return;
    if (reason) return app.notice(reason+' · '+(scene.hint??'Center a nearby subject.'),true);
    try { record({subject,range},scene); }
    catch { app.notice('Unable to capture this frame. Try again.',true); }
  });
  app.survey={mount,get last(){return last;},get leave(){return source?.leave;}};
}
