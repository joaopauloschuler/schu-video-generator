import * as THREE from "three";
import {DISPLAY_GLSL,AIR_GLSL} from "vidgen/space-air";
import {bodyOcclusion,pressureCabin,servicePort,vehicleShell} from "vidgen/space-rover";
import {surfaceMap,HIGHLIGHT_GLSL} from "./surface-maps.js";
import {ramp,hash} from "./planet-noise.js";
import {REFLECTION_GLSL} from "./planet-motorway-material.js";
import {trafficCapacity} from "./planet-motorway-traffic.js";

const paint = -1, glass = -2, head = -3, tail = -4;
const trim = 0x19202a, alloy = 0xc1cbd0, white = 0xe4ebed, amber = 0xffae31;
const finishes = [0x29404d,0xe33e26,0xffbc2d,0x457cc1,0xf7f5eb,0x14a7c5,0x9faeb8,0x67a050];

function earthBody(kind,part,box) {
  const truck = kind === "lorry", estate = kind === "estate";
  const width = truck ? 1.21 : .94, end = truck ? 6 : 2.25;
  const axle = truck ? [-4.8,-2.3,3.68,4.95] : [-1.44,1.45];
  const tyre = truck ? .51 : .345, halfTrack = width-.113;
  box(trim,0,tyre+.06,0,1.95*width,.32,end*1.93);
  if (truck) {
    box(paint,0,1.35,-4.7,2.38,1.57,2.55);
    box(glass,0,2.43,-4.86,2.31,1.18,2.21);
    box(paint,0,2.47,-3.75,2.38,1.32,.62);
    box(paint,0,3.2,-4.69,2.39,.46,2.5);
    box(trim,0,1.32,-5.99,1.53,.94,.07);
    for (let i = 0; i < 4; i++) box(alloy,0,1.16+i*.14,-6.04,1.4,.032,.025);
    box(white,0,2.4,1.41,2.46,2.98,9.14);
    box(trim,0,1,1.41,2.5,.18,9.18);
    box(paint,0,2.02,1.41,2.48,.55,9.17);
    box(paint,0,3.74,1.41,2.48,.14,9.17);
    box(trim,0,2.47,6,.037,2.74,.05);
    for (const k of [-1,1]) {
      box(trim,k*1.125,2.42,-5.89,.085,1,.18);
      box(alloy,k*.68,2.46,6.02,.045,2.8,.045);
      box(trim,k*.6,1.61,6.05,.28,.062,.08);
      box(amber,k*1.08,3.77,6.02,.18,.1,.06);
      for (let z = -3; z < 6; z += 2) box(amber,k*1.25,1,z,.05,.11,.17);
    }
  } else {
    const roof = estate ? 1.65 : 1.42, back = estate ? 1.72 : .63;
    part(paint,vehicleShell([[-2.25,.86,.28,.79],[-1.55,.95,.22,.93],
      [-.83,.96,.22,1.01],[1.68,.96,.22,1.04],[2.25,.89,.3,.97]]));
    part(glass,vehicleShell([[-1.34,.84,.87,.94],[-.49,.86,.92,roof],
      [back,.85,.94,roof],[2,.84,.93,1.01]]));
    box(paint,0,roof,-.21+back/2,1.33,.066,back+.53);
    box(trim,0,.5,-2.25,1.08,.24,.04);
    box(trim,0,.7,2.25,1.76,.18,.036);
    box(alloy,0,.605,2.274,1.46,.024,.037);
    box(alloy,0,.7,2.276,.12,.059,.03);
    box(tail,0,roof-.015,back+.063,.54,.056,.044);
    for (const k of [-1,1]) {
      part(paint,new THREE.BoxGeometry(.086,.056,Math.hypot(2-back,roof-.99))
        .rotateX(Math.atan2(roof-.99,2-back)).translate(k*.631,(roof+.99)/2,(2+back)/2));
      box(trim,k*.836,1.125,.35,.072,.33,.12);
      box(alloy,k*.95,.84,.26,.046,.055,.23);
      box(trim,k*.91,.32,0,.1,.1,2.27);
      if (estate) box(trim,k*.59,roof+.065,.65,.062,.07,1.91);
    }
  }
  box(trim,0,.4,end,1.96*width,.17,.1);
  box(white,0,.54,end+.06,.53,.13,.03);
  for (const k of [-1,1]) {
    box(trim,k*(width+.064),truck ? 2.32 : 1.04,truck ? -5.72 : -.88,.23,truck ? .54 : .13,.17);
    box(head,k*width*.76,.675,-end,.44,.17,.095);
    box(tail,k*width*.75,.72,end+.042,.46,.135,.08);
    for (const z of axle) {
      for (const [radius,length,tint] of [[1,.31,0x11141a],[.62,.33,alloy],[.4,.34,trim],[.19,.35,alloy]]) {
        const r = tyre*radius;
        part(tint,new THREE.CylinderGeometry(r,r,length,12).rotateZ(Math.PI/2)
          .translate(k*halfTrack,tyre,z));
      }
    }
  }
  return [axle,halfTrack,tyre];
}

// The same ports and glass as the drivable pods, with flat wheel faces for instancing.
const beacon = -5;
function planetaryBody(kind,part,box) {
  const truck = kind === "lorry", van = kind === "estate";
  const end = truck ? 6 : 2.25, width = truck ? 1.27 : 1.06;
  const tyre = truck ? .57 : .445, sill = 2*tyre, halfTrack = width-.183;
  const axles = truck ? [-4.96,-3.41,3.59,5.07] : van ? [-1.46,.24,1.46] : [-1.46,1.46];
  const roof = truck ? 3.27 : van ? 2.36 : 1.97;
  const back = truck ? -3.05 : van ? .76 : 1.92;
  box(trim,0,tyre+.12,0,1.38*width,.34,2*end-.18);
  box(paint,0,sill,0,2*width,.19,2*end-.44);
  pressureCabin(part,{nose:-end,tail:back,base:sill,roof,width:width*.93,paint:white,glass});
  box(paint,0,roof,(-end+back)/2,.93*width,.083,(back+end)*.41);
  if (truck) {
    for (const z of [-1.51,1.46,4.43]) {
      for (const [r,d,tint] of [[1.27,2.81,white],[1.31,.58,paint]]) {
        part(tint,new THREE.CylinderGeometry(r,r,d,8).rotateY(Math.PI/8).rotateX(Math.PI/2),[0,2.39,z]);
      }
      for (const s of [-1,1]) {
        part(trim,new THREE.CylinderGeometry(1.32,1.32,.129,8,1,true)
          .rotateY(Math.PI/8).rotateX(Math.PI/2),[0,2.39,z+s*1.14]);
        box(beacon,1.214*s,2.41,z,.04,.22,.39);
      }
    }
    servicePort(part,0,2.39,5.871,.961,beacon,12);
    part(alloy,new THREE.CircleGeometry(.537,8),[0,2.39,5.951]);
    box(paint,0,2.39,5.963,.776,.29,.06);
  } else {
    box(trim,0,sill+.37,1.49,1.46,.85,1.33);
    if (van) {
      box(paint,0,1.56,1.29,1.16,1.32,1.67);
      box(trim,0,2.393,.34,1.37,.19,2.49);
      for (let i=0;i<5;i++) box(0x386692,0,2.49,-.65+.49*i,1.27,.06,.395);
      box(alloy,-.731,2.39,1.42,.049,.91,.049);
      box(beacon,-.731,2.82,1.42,.258,.115,.164);
    }
    const hatch = van ? 1.58 : 1.206;
    servicePort(part,0,hatch,2.143,van ? .494 : .427,beacon,12);
    part(white,new THREE.CircleGeometry(van ? .267 : .226,8),[0,hatch,2.225]);
    box(trim,0,hatch,2.236,.087,.284,.032);
    box(amber,0,hatch,2.254,.238,.059,.038);
    box(alloy,0,.678,2.183,1.65,.113,.123);
  }
  for (const s of [-1,1]) {
    const x = s*halfTrack;
    if (van) {
      part(white,new THREE.CylinderGeometry(.212,.212,1.15,8),[x,1.596,1.565]);
      part(paint,new THREE.CylinderGeometry(.222,.222,.28,8),[x,1.596,1.565]);
    } else if (!truck) {
      part(paint,vehicleShell([[.07,.106,.939,1.051],[1.412,.154,.922,1.762],
        [2.148,.116,.884,1.45]]),[x,0,0]);
      box(white,.567*s,1.378,2.155,.172,.625,.085);
      box(amber,.567*s,1.532,2.205,.176,.116,.04);
    }
    box(trim,x,sill,-end+.132,.369,.304,.257);
    box(head,x,sill,-end,.31,.18,.081);
    box(beacon,x*.77,sill+.267,-end-.02,.339,.059,.057);
    box(trim,x,sill+.202,end-.09,.265,.656,.182);
    box(tail,x,sill+.271,end+.017,.189,.442,.091);
    box(tail,x*.783,sill-.019,end+.01,.52,.076,.092);
    for (const z of axles) {
      part(trim,new THREE.CylinderGeometry(tyre,tyre,.356,12).rotateZ(Math.PI/2),[x,tyre,z]);
      for (const [color,r,depth] of [[alloy,.685,.181],[paint,.469,.19]]) {
        part(color,new THREE.CircleGeometry(tyre*r,12).rotateY(s*Math.PI/2),[x+s*depth,tyre,z]);
      }
    }
  }
  return [axles,halfTrack,tyre];
}

function body(kind,build) {
  const points = [], colors = [], color = new THREE.Color();
  const windows = new THREE.Box3();
  function part(tint,geometry,at) {
    if (at) geometry.translate(...at);
    color.setHex(tint < 0 ? 0xffffff : tint);
    const {position} = geometry.attributes, {index} = geometry;
    if (tint === glass) windows.setFromBufferAttribute(position);
    for (let i = 0; i < (index?.count ?? position.count); i++) {
      const j = index ? index.getX(i) : i;
      points.push(position.getX(j),position.getY(j),position.getZ(j));
      colors.push(color.r,color.g,color.b,tint === alloy ? 6 : Math.max(0,-tint));
    }
    geometry.dispose();
  }
  const lamp = new THREE.Vector3();
  function box(tint,x,y,z,w,h,d) {
    if (tint === head) lamp.set(x,y,z-d/2);
    part(tint,new THREE.BoxGeometry(w,h,d).translate(x,y,z));
  }
  const wheels = build(kind,part,box);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(points,3));
  geometry.setAttribute("panel",new THREE.Float32BufferAttribute(colors,4));
  geometry.userData.lamp = lamp;
  geometry.computeVertexNormals();
  bodyOcclusion(geometry,windows,...wheels);
  geometry.deleteAttribute("normal");
  return geometry;
}

const vertexShader = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
attribute vec4 lights;
varying vec4 vLights, vPanel;
varying vec3 vRay;
#ifndef GROUND
attribute vec4 panel;
attribute float roadSpeed;
attribute float occlusion;
varying float vAmbientVisibility;
varying vec2 vFinish;
#endif
void main() {
  vLights = lights;
  #ifdef GROUND
    vPanel = vec4(position.xz,0.,0.);
  #else
    vLights.z = roadSpeed;
    vFinish = position.xy + position.z * vec2(.71,-.83);
    vPanel = vec4(panel.a == 1. ? instanceColor : panel.rgb,panel.a);
    vAmbientVisibility = panel.a >= 2. && panel.a <= 5. ? 1. : 1.-occlusion;
  #endif
  vec4 eye = modelViewMatrix * instanceMatrix * vec4(position,1.);
  vRay = eye.xyz * mat3(viewMatrix);
  gl_Position = projectionMatrix*eye;
  #include <logdepthbuf_vertex>
}`;

const fragmentShader = /* glsl */`
#include <logdepthbuf_pars_fragment>
${DISPLAY_GLSL}
#ifdef ATMOSPHERE
${AIR_GLSL}
#endif
#ifndef GROUND
${HIGHLIGHT_GLSL}
${REFLECTION_GLSL}
uniform sampler2D uLacquer;
varying float vAmbientVisibility;
varying vec2 vFinish;
#endif
uniform vec3 uSun;
uniform float uDisplay;
varying vec4 vLights, vPanel;
varying vec3 vRay;
void main() {
  #include <logdepthbuf_fragment>
  float tunnel = vLights.x, braking = vLights.y;
  vec3 up = normalize(cameraPosition+vRay);
  float day = smoothstep(-.1,.14,dot(uSun,up))*(1.-tunnel);
  float d = length(vRay);
  float alpha = (1.-smoothstep(420.,610.,d))*vLights.w;
  vec3 col;
  #ifdef GROUND
    float truck = vLights.z;
    float width = mix(.96,1.26,truck), end = mix(2.25,6.,truck);
    float x = abs(vPanel.x), z = vPanel.y;
    vec2 delta = max(vec2(0.),vec2(x-width+.12,abs(z)-end+.33));
    float shade = .83*(1.-smoothstep(.06,.76,length(delta)));
    float spread = max(0.,-z-end);
    float beam = smoothstep(0.,.9,spread)*(1.-smoothstep(.8,9.,spread));
    beam *= (1.-smoothstep(.24,.97+spread*.21,abs(x-.77)))*(1.-day);
    float stop = braking*(1.-smoothstep(.1,1.5,length(vec2(x-.78,z-end))));
    col = vec3(.41,.44,.49)*beam+vec3(.89,.022,.003)*stop;
    alpha *= max(shade,.58*max(stop,beam));
  #else
    vec3 normal = normalize(cross(dFdx(vRay),dFdy(vRay)));
    float lacquer = texture2D(uLacquer,vFinish).g;
    if (dither(gl_FragCoord.xy) > alpha) discard;
    // In the live display target the solid batch carries signed road speed in alpha.
    alpha = uDisplay > 1.5 ? 2.+vLights.z/64. : 1.;
    vec3 reflected = reflect(vRay/d,normal);
    float sky = smoothstep(-.08,.44,dot(reflected,up));
    float sun = max(0.,dot(normal,uSun));
    float glint = pow(max(0.,dot(reflected,uSun)),44.);
    vec3 light = mix(vec3(.095,.128,.19),vec3(.53,.41,.29),tunnel);
    light = mix(light,vec3(.29,.37,.49),day)*vAmbientVisibility+day*sun*vec3(1.55,1.38,1.14);
    col = vPanel.rgb*light;
    float mode = floor(vPanel.a+.5);
    if (mode == 1. || mode == 2. || mode == 6.) {
      float rim = pow(1.-clamp(dot(normal,-vRay/d),0.,1.),4.);
      float roughness = mode == 1. ? .38*lacquer : mode == 2. ? .17 : .32;
      vec3 ambient = vec3(mode == 1. ? day*sky : 0.);
      #ifdef REFLECTIONS
        if (uRadianceGain > 0.) ambient = radiance(reflected,roughness)*(1.-tunnel);
      #endif
      ambient *= vAmbientVisibility;
      if (mode == 1.) {
        col += (.085+.36*rim)*ambient+.012*day*highlight(normal,vRay/d,uSun,roughness);
      } else if (mode == 2.) {
        col = vec3(.06,.145,.24)*(.3+sky*1.7)*light+glint*day+(.13+.57*rim)*ambient;
      } else {
        col += .78*vPanel.rgb*ambient;
      }
    }
    if (mode == 3.) col = vec3(3.,2.8,2.25);
    if (mode == 4.) col = vec3(1.,.017,.006)*mix(.66,5.,braking);
    if (mode == 5.) col = vec3(.066,1.7,2.2);
    #ifdef VEHICLE_LIGHTS
      col += lampLight(vRay,vPanel.rgb);
    #endif
    #ifdef ATMOSPHERE
      if (d > 90.) col = mix(col,airThrough(col,vRay),smoothstep(90.,240.,d)*(1.-tunnel));
    #endif
  #endif
  gl_FragColor = vec4(uDisplay > .5 ? display(col,uDisplay) : col,alpha);
}`;

/** Three instanced bodies and one transparent batch for the contact and light on the road. */
export function motorwayFleet(road,material,air) {
  const object = new THREE.Group(), matrix = new THREE.Matrix4();
  const point = new THREE.Vector3(), right = new THREE.Vector3(), up = new THREE.Vector3(), back = new THREE.Vector3();
  const color = new THREE.Color();
  function shader(ground) {
    const skin = new THREE.ShaderMaterial({vertexShader,fragmentShader,side:THREE.DoubleSide,
      defines:{GROUND:ground,ATMOSPHERE:!ground && material.defines.ATMOSPHERE,
        REFLECTIONS:!ground && material.defines.REFLECTIONS},
      uniforms:{...material.uniforms,uLacquer:{value:surfaceMap("lacquer")}},
      transparent:ground,depthWrite:!ground,toneMapped:false});
    skin.onBeforeRender = material.onBeforeRender;
    return skin;
  }
  const metal = shader(false), contact = shader(true);
  if (air?.shadowsOn) air.shadowsInto(metal);
  air?.lamps?.bind(metal);
  function batch(geometry,skin) {
    geometry.setAttribute("lights",new THREE.InstancedBufferAttribute(new Float32Array(4*trafficCapacity),4));
    if (skin===metal) geometry.setAttribute("roadSpeed",new THREE.InstancedBufferAttribute(new Float32Array(trafficCapacity),1));
    const mesh = new THREE.InstancedMesh(geometry,skin,trafficCapacity);
    mesh.frustumCulled = false;
    object.add(mesh);
    return mesh;
  }
  const build = road.worldId && road.worldId !== "earth" ? planetaryBody : earthBody;
  const bodies = new Map(["car","estate","lorry"].map(kind => [kind,batch(body(kind,build),metal)]));
  const shadows = batch(new THREE.PlaneGeometry(6,32).rotateX(-Math.PI/2).translate(0,.037,-4),contact);
  function update(eye,cars) {
    object.position.copy(eye);
    for (const mesh of object.children) mesh.count = 0;
    for (const car of cars) {
      const {s,direction,lateral,offset} = car;
      const deck = road.sample(s,offset);
      up.fromArray(deck.up);
      point.copy(up).multiplyScalar(road.radius+deck.height).sub(eye);
      if (point.lengthSq() > 630**2) continue;
      right.fromArray(deck.right);
      back.fromArray(deck.forward).addScaledVector(up,deck.grade).multiplyScalar(-direction)
        .addScaledVector(right,-lateral).normalize();
      right.crossVectors(up,back).normalize();
      up.crossVectors(back,right);
      matrix.makeBasis(right,up,back).setPosition(point);
      const mesh = bodies.get(car.kind);
      const tunnel = deck.structure === "tunnel" ? 1 : 0;
      const visibility = ramp(5,75,direction > 0 ? road.length-s : s);
      air?.lamps?.traffic(matrix,mesh.geometry.userData.lamp,tunnel,visibility);
      const shade = (hash(car.id+road.seed)>>>0)%finishes.length;
      mesh.setColorAt(mesh.count,color.setHex(finishes[shade]));
      mesh.geometry.attributes.roadSpeed.setX(mesh.count,direction*(car.speed ?? 0));
      for (const draw of [mesh,shadows]) {
        draw.geometry.attributes.lights.setXYZW(draw.count,tunnel,Number(car.braking),Number(car.kind === "lorry"),visibility);
        draw.setMatrixAt(draw.count++,matrix);
      }
    }
    for (const mesh of object.children) {
      mesh.visible = mesh.count > 0;
      mesh.geometry.attributes.lights.needsUpdate = mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = mesh.geometry.attributes.roadSpeed.needsUpdate = true;
    }
  }
  function dispose() {
    for (const mesh of object.children) {
      mesh.geometry.dispose();
      mesh.dispose();
    }
    metal.dispose();
    contact.dispose();
  }
  return {object,update,dispose};
}
