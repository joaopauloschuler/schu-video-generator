import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { PITCH, sockets } from './yard-blueprint.mjs';
import { bounds, frameCamera, placeBlock, sectionBounds } from './yard-spatial.mjs';
import { createStudio } from './yard-studio.mjs';
import { createShip } from './yard-ship.mjs';
import { createTurnGuide } from './yard-turn-guide.mjs';
export { canInspect } from './yard-rooms.mjs';

function socketField() {
  const material = new THREE.ShaderMaterial({
    transparent:true, depthWrite:false, uniforms:{ pixels:{value:24} },
    vertexShader:`
      #include <common>
      #include <logdepthbuf_pars_vertex>
      uniform float pixels;
      void main() {
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
        gl_PointSize = pixels;
        #include <logdepthbuf_vertex>
      }`,
    fragmentShader:`
      #include <logdepthbuf_pars_fragment>
      void main() {
        #include <logdepthbuf_fragment>
        vec2 p = abs(gl_PointCoord-.5)*2.;
        float d = length(p);
        float rim = 1.-smoothstep(.045,.12,abs(d-.85));
        float crosshair = (1.-smoothstep(.07,.14,min(p.x,p.y)))*(1.-smoothstep(.45,.51,max(p.x,p.y)));
        gl_FragColor = vec4(mix(vec3(.024,.14,.18),vec3(.41,.99,.94),max(rim,crosshair)),
                            1.-smoothstep(.87,.98,d));
      }`,
  });
  const field = new THREE.Points(new THREE.BufferGeometry(),material);
  field.visible = false;
  field.renderOrder = 7;
  return field;
}

function balanceGuide() {
  const group = new THREE.Group();
  const marker = new THREE.Group();
  for (let i=0;i<4;i++) {
    marker.add(new THREE.Mesh(new THREE.CircleGeometry(.26,12,i*Math.PI/2,Math.PI/2),
      new THREE.MeshBasicMaterial({color:i%2 ? 0x292317 : 0xffbd48})));
  }
  marker.add(new THREE.Mesh(new THREE.RingGeometry(.25,.294,48),new THREE.MeshBasicMaterial({color:0xffbd48})));
  const arrow = new THREE.ArrowHelper(undefined,undefined,1,0x6af8ee);
  const lift = new THREE.ArrowHelper(new THREE.Vector3(0,1,0),undefined,1,0xff91ca);
  const turn = createTurnGuide();
  group.add(marker,arrow,lift,turn.group);
  group.traverse(node => {
    if (!node.material) return;
    Object.assign(node.material,{depthWrite:false,depthTest:false,toneMapped:false,transparent:true});
    node.renderOrder ||= node.parent===marker ? 10 : 9;
  });
  group.visible = false;
  return {group,marker,arrow,lift,turn};
}

function disposeTree(tree) {
  tree.traverse(node => {
    node.geometry?.dispose();
    node.material?.dispose();
  });
}

/** Event-driven canvas. Host UI owns edit commands and tap / drag recognition. */
export function createHangar(canvas, initial, options = {}) {
  const renderer = options.renderer ?? new THREE.WebGLRenderer({canvas,antialias:true,logarithmicDepthBuffer:true});
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36,1,.04,2500);
  const controls = new OrbitControls(camera,canvas);
  controls.minDistance = .87;
  controls.maxDistance = 1250;
  controls.rotateSpeed = .79;
  const studio = createStudio(scene), ship = createShip(initial);
  const lighting = rigEnvironment(renderer,scene);
  const field = socketField(), {group:guide,marker,arrow,lift,turn} = balanceGuide();
  const ghostRoot = new THREE.Group(), highlights = new THREE.Group();
  const highlight = ship.marker.material.clone();
  highlight.color.setHex(0x73f3df);
  const preview = new THREE.MeshBasicMaterial({transparent:true,depthWrite:false,opacity:.36});
  scene.add(ship.object,field,guide,ghostRoot,highlights);

  let blueprint = initial, box = bounds(initial), active = true, placing = false, inspected = null;
  let demo, animation, panel;
  let width, height, saved, hints = [], lifted, fitted = true;
  const target = controls.target;
  const mouse = new THREE.Vector2(), ray = new THREE.Raycaster(), point = new THREE.Vector3();

  function spin(now) {
    animation = null;
    if (!demo || !active) return;
    demo.update(now/1000,.9);
    draw();
  }
  function draw() {
    if (!active || !width || !height) return;
    if (demo && !animation) animation = requestAnimationFrame(spin);
    studio.update(camera);
    if (guide.visible) {
      marker.quaternion.copy(camera.quaternion);
      turn.fit(camera,width,height);
    }
    renderer.render(scene,camera);
  }
  function refresh() {
    if (!controls.update()) draw();
  }
  function frame() {
    fitted = true;
    if (inspected) frameCamera(camera,target,box,new THREE.Vector3(.71,1.11,1.35));
    else {
      const hull = blueprint.parts.map(part => bounds({parts:[part]}));
      if (placing) {
        for (const hint of hints) hull.push(bounds({parts:[{at:hint.at,scale:.48}]}));
        if (lifted) hull.push(...sectionBounds(lifted));
        else if (panel) {
          // Keep the sockets stationary while the pilot previews either side.
          for (const side of [-1,1]) {
            const skin = bounds({parts:[{...panel,side,at:[0,0,0]}]});
            for (const {at} of hints) hull.push(skin.clone().translate(point.fromArray(at).multiplyScalar(PITCH)));
          }
        }
      }
      frameCamera(camera,target,box,undefined,hull);
    }
    refresh();
  }
  function resize() {
    if (!active || !canvas.clientWidth || !canvas.clientHeight) return;
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    camera.aspect = width/height;
    camera.updateProjectionMatrix();
    const ratio = Math.min(devicePixelRatio,2);
    renderer.setDrawingBufferSize(width,height,ratio);
    field.material.uniforms.pixels.value = (width<520?26:22)*ratio;
    if (fitted) frame();
    else draw();
  }
  function targets() {
    hints = [];
    const seen = new Set(), positions = [];
    for (const socket of lifted?.sockets ?? sockets(blueprint)) {
      const key = socket.at.join();
      if (seen.has(key)) continue;
      seen.add(key);
      hints.push(socket);
      positions.push(...socket.at.map(v => v*PITCH));
    }
    field.geometry.dispose();
    field.geometry = new THREE.BufferGeometry();
    field.geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  }
  function pick(clientX,clientY) {
    if (!active || inspected) return null;
    const rect = canvas.getBoundingClientRect();
    mouse.set((clientX-rect.left)/rect.width*2-1,1-(clientY-rect.top)/rect.height*2);
    if (Math.abs(mouse.x)>1 || Math.abs(mouse.y)>1) return null;
    ray.setFromCamera(mouse,camera);
    const hit = ray.intersectObjects(Array.from(ship.parts.values()),true).find(h => h.object.visible);
    if (field.visible) {
      let best = width<520?21:16, found;
      const depth = hit ? point.copy(hit.point).project(camera).z : 1;
      for (const socket of hints) {
        point.fromArray(socket.at).multiplyScalar(PITCH).project(camera);
        if (point.z < -1 || point.z > depth) continue;
        const distance = .5*Math.hypot((point.x-mouse.x)*rect.width,(point.y-mouse.y)*rect.height);
        if (distance<best) {
          best = distance;
          found = socket;
        }
      }
      if (found) return found;
    }
    let node = hit?.object;
    while (node && !node.userData.partId) node = node.parent;
    return node ? {id:node.userData.partId} : null;
  }
  function select(id, section) {
    ship.select(id);
    highlights.clear();
    for (const part of section?.parts ?? []) {
      if (part.id === id) continue;
      const marker = ship.marker.clone();
      marker.material = highlight;
      marker.position.fromArray(part.at).multiplyScalar(PITCH);
      marker.scale.setScalar(.882*part.scale);
      highlights.add(marker);
    }
    draw();
  }
  function ghost(value, valid=true) {
    if (!value && !ghostRoot.visible) return;
    ghostRoot.visible = !!value;
    if (value) {
      const parts = Array.isArray(value) ? value : [value];
      if (parts.length !== ghostRoot.children.length ||
          parts.some((p,i) => ghostRoot.children[i].name !== p.type)) {
        ghostRoot.clear();
        for (const part of parts) {
          const group = new THREE.Group(), shape = ship.preview(part.type);
          group.name = part.type;
          group.add(shape);
          ghostRoot.add(group);
          shape.traverse(mesh => {
            if (mesh.isMesh) mesh.material = preview;
          });
        }
      }
      preview.color.setHex(valid?0x67ffe3:0xff674b);
      parts.forEach((part,i) => {
        const group = placeBlock(ghostRoot.children[i],part);
        ship.fitPanel(group.children[0],part);
        if (lifted && part.id === lifted.id) {
          ship.marker.visible = true;
          ship.marker.position.copy(group.position);
          ship.marker.scale.setScalar(.882*part.scale);
        }
      });
    }
    draw();
  }
  function inspect(id) {
    const part = blueprint.parts.find(p => p.id===id);
    if (!part && !inspected) return;
    if (!inspected) saved = { eye:camera.position.clone(), at:target.clone(), fitted };
    inspected = part?.id;
    demo = ship.inspect(inspected);
    box = bounds(part ? {parts:[part]} : blueprint);
    studio.fit(box);
    field.visible = placing && !part;
    ghostRoot.visible = guide.visible = false;
    if (part || saved.fitted) frame();
    else {
      camera.position.copy(saved.eye);
      target.copy(saved.at);
      fitted = false;
      refresh();
    }
  }
  function setBlueprint(bp) {
    const reset = inspected || bp.id!==blueprint.id;
    demo = null;
    inspected = null;
    blueprint = bp;
    box = bounds(bp);
    ship.setBlueprint(bp);
    studio.fit(box);
    if (placing) targets();
    field.visible = placing;
    ghostRoot.visible = guide.visible = false;
    if (reset || fitted) frame();
    else draw();
  }
  function overlay(report) {
    guide.visible = !!report && !inspected;
    if (guide.visible) {
      marker.position.fromArray(report.com);
      // A long span should not make the guides dwarf the fuselage.
      const diagonal = box.getSize(point).length();
      const size = blueprint.parts.some(p => p.side) ? diagonal*.56 : diagonal;
      marker.scale.setScalar(Math.max(.55,size*.095));
      turn.setTurn(report,size);
      lift.visible = !!report.wing;
      if (lift.visible) {
        lift.position.fromArray(report.wing.centre);
        lift.setLength(size*.25,size*.065,size*.042);
      }
      arrow.visible = !!report.thrustCenter && report.thrustN>0;
      if (arrow.visible) {
        arrow.position.fromArray(report.thrustCenter);
        arrow.setDirection(point.fromArray(report.thrust).normalize());
        arrow.setLength(size*.6,size*.067,size*.042);
      }
    }
    draw();
  }
  function clean(render) {
    const restore = [ship.marker,field,guide,ghostRoot,highlights].filter(o => o.visible);
    try {
      for (const o of restore) o.visible = false;
      return render();
    } finally {
      for (const o of restore) o.visible = true;
    }
  }
  function snapshot() {
    try {
      return clean(() => {
        draw();
        return canvas.toDataURL('image/png');
      });
    } finally { draw(); }
  }
  // The editor can be inspecting a single room. Frame only the visible hull.
  function turntable(output) {
    const lens = camera.clone(), centre = new THREE.Vector3();
    const back = camera.position.clone().sub(target);
    const bearing = Math.atan2(back.x,back.z);
    const hull = inspected ? [box] : blueprint.parts.map(part => bounds({parts:[part]}));
    return (angle,high) => {
      demo?.update(angle,.9);
      lens.aspect = output.width/output.height;
      lens.updateProjectionMatrix();
      back.set(Math.sin(bearing+angle),high ? 1.4 : .43,Math.cos(bearing+angle));
      frameCamera(lens,centre,box,back,hull);
      studio.update(lens);
      clean(() => renderer.render(scene,lens));
    };
  }
  // OrbitControls also starts on a tap. Keep automatic framing until
  // the user has actually moved the camera.
  let navigating = false;
  controls.addEventListener('start',() => { navigating=true; });
  controls.addEventListener('end',() => { navigating=false; });
  controls.addEventListener('change',() => {
    if (navigating) {
      fitted = false;
      if (!lifted) ghostRoot.visible = false;
    }
    draw();
  });
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  studio.fit(box);
  ghostRoot.visible = false;
  resize();
  return {
    renderer, camera, scene, controls, ship, setBlueprint, frame, draw, inspect, pick, ghost, overlay, snapshot, turntable,
    select,
    focus(id) {
      const part = ship.parts.get(id);
      if (!part) return;
      fitted = false;
      const back = point.subVectors(camera.position,target);
      target.copy(part.position);
      camera.position.copy(target).add(back.setLength(Math.min(back.length(),6)));
      refresh();
    },
    zoom(scale) {
      fitted = false;
      camera.position.sub(target).multiplyScalar(1/scale).add(target);
      refresh();
    },
    turn(radians) { fitted = false; controls.rotateLeft(radians); },
    placement(enabled, section, wing) {
      if (!wing && !panel && placing===enabled && lifted===section) return;
      panel = wing;
      placing = enabled;
      lifted = section;
      if (enabled) targets();
      field.visible = enabled && !inspected;
      if (!enabled) ghostRoot.visible = false;
      if (fitted) frame();
      else draw();
    },
    setActive(enabled) {
      active = controls.enabled = enabled;
      if (active) resize();
    },
    dispose() {
      active = false;
      cancelAnimationFrame(animation);
      observer.disconnect();
      controls.dispose();
      ship.dispose();
      highlights.clear();
      highlight.dispose();
      ghostRoot.clear();
      preview.dispose();
      lighting?.dispose();
      disposeTree(scene);
      if (!options.renderer) renderer.dispose();
    },
  };
}
