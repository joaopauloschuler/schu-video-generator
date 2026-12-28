import { PIGMENT_COLORS } from './universe-journal.mjs';
import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { footfall,walkerMotion } from './universe-forest.mjs';
import { range } from './universe-surface.mjs';

const {sin,cos,PI}=Math, {smoothstep}=THREE.MathUtils;
const sides=[-1,1],night=0x111932,blue=0x215779,pearl=0xffebad,teal=0x46ffd0;
const up=new THREE.Vector3(0,1,0),dir=new THREE.Vector3();

// The insects, browsed flowers and dorsal fans share the same curling,
// scalloped membrane. Branching veins follow the inherited cross bands.
function membrane() {
  const blade=new THREE.PlaneGeometry(1,1,12,30);
  const {position,uv}=blade.attributes;
  for (let i=0;i<position.count;i++) {
    const v=uv.getY(i),u=uv.getX(i)*2-1;
    const width=sin(v*PI)**.7*(.41+v)*(.94+.06*cos(v*43));
    position.setXYZ(i,u*width,v,.24*v*v+.11*u*u*width-.067*sin(v*PI*2));
  }
  blade.computeVertexNormals();
  return blade;
}

function veins(bands) {
  const mat=new THREE.MeshPhongMaterial({side:THREE.DoubleSide,shininess:32});
  mat.defines={USE_UV:''};
  mat.customProgramCacheKey=()=>String(bands);
  mat.onBeforeCompile=shader=>{
    shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
      float margin=abs(vUv.x*2.-1.);
      float veinPhase=(vUv.y-.093*margin+.013*sin(17.*vUv.x))*6.283185*${bands}.;
      float rib=pow(.5+.5*cos(veinPhase),9.);
      float fine=pow(.5+.5*cos(veinPhase*3.),7.);
      float vein=exp(-margin*31.)+rib*.62+fine*.17;
      float edge=smoothstep(.83,.98,margin);
      outgoingLight=outgoingLight*(.54-.4*margin)+diffuseColor.rgb*(.22+edge+vein);
      outgoingLight+=vec3(.07,.58,.85)*vein*vein+vec3(.12,.059,.02)*edge;
      #include <opaque_fragment>
    `);
  };
  return mat;
}

// Each subject remains independently raycastable, with three draw calls
// regardless of its number of bones, petals and eyes.
export function anatomy(s,kit,skinLimit=80,lampLimit=36) {
  const root=s.object=new THREE.Group();
  const tint=new THREE.Color(),matrix=new THREE.Object3D();
  function batch(shape,material,limit) {
    const mesh=new THREE.InstancedMesh(shape,material,limit);
    mesh.boundingSphere=new THREE.Sphere(new THREE.Vector3(0,1,0),4);
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    root.add(mesh);
    return mesh;
  }
  const skin=batch(kit.ball,kit.skin,skinLimit),lamp=batch(kit.ball,kit.lamp,lampLimit);
  const blade=batch(kit.blade,kit.veins,20);
  function place(mesh,color,x,y,z,w,h,d,pitch=0,yaw=0,roll=0) {
    matrix.position.set(x,y,z);
    matrix.scale.set(w,h,d);
    matrix.rotation.set(pitch,yaw,roll,'YXZ');
    matrix.updateMatrix();
    mesh.setMatrixAt(mesh.count,matrix.matrix);
    mesh.setColorAt(mesh.count++,tint.setHex(color));
  }
  function bone(color,a,b,w) {
    matrix.position.lerpVectors(a,b,.5);
    dir.subVectors(b,a);
    matrix.scale.set(w,dir.length()*.59,w);
    matrix.quaternion.setFromUnitVectors(up,dir.normalize());
    matrix.updateMatrix();
    skin.setMatrixAt(skin.count,matrix.matrix);
    skin.setColorAt(skin.count++,tint.setHex(color));
  }
  return {
    bone,oval:place.bind(null,skin),light:place.bind(null,lamp),leaf:place.bind(null,blade),
    start() {skin.count=lamp.count=blade.count=0;},
    finish() {
      for (const mesh of root.children) {
        mesh.instanceMatrix.needsUpdate=true;
        if (mesh.instanceColor) mesh.instanceColor.needsUpdate=true;
      }
    },
  };
}

function harpback(s,parts,field) {
  const {oval,light,bone,leaf}=parts,{object,size,traits}=s;
  const tint=PIGMENT_COLORS[traits.pigment],span=traits.span/100;
  const hip=new THREE.Vector3(),knee=hip.clone(),foot=hip.clone(),snout=hip.clone();
  const skin=size<.8?0x4c3e79:blue;
  return (pose,t)=>{
    const p=walkerMotion(s,t);
    const floor=field.height(p.x,p.z);
    object.position.set(p.x,floor,p.z);
    object.rotation.y=p.yaw;
    const alert=1-smoothstep(range(p,pose),2,5.3);
    const dip=(1-alert)*p.feed;
    const y=1.22+.037*sin(10.65*p.distance)*p.gait+.023*sin(2.1*t);
    const neck=y+.51-.86*dip+.24*alert;
    const nose=-1.31-.23*dip;
    s.behavior=alert>.48?'Watching':dip>.6?'Browsing':p.gait>.65?'Walking':'Listening';
    s.position.set(p.x-.17*size*sin(p.yaw),floor+size*(y+.1),p.z-.17*size*cos(p.yaw));
    oval(skin,0,y,0,.47,.49,1.09,-.09);
    oval(pearl,0,y-.17,-.04,.422,.38,.88);
    for (let i=0;i<5;i++) {
      const k=i*.29-.58;
      oval(night,0,y+.23,k,.456,.33,.24,.38);
      for (const side of sides) {
        light(tint,.447*side,y+.23,k,.032,.105,.055,.35);
        const flare=.45+.25*sin(t*1.87-i*.47)+.67*alert;
        leaf(tint,.21*side,y+.31,k,.215,(1.06-.35*i/4)*span,.84,.46+i*.091,0,-side*flare);
      }
    }
    bone(skin,hip.set(0,y,-.52),snout.set(0,neck,nose),.255);
    oval(skin,0,neck,nose,.34,.32,.42,-.13);
    oval(pearl,0,neck-.128,nose-.21,.265,.17,.338,.11);
    oval(night,0,neck-.124,nose-.47,.198,.086,.108);
    const blink=1-.93*Math.max(0,cos(1.63*t+s.phase))**180;
    for (const side of sides) {
      const x=side*.287;
      oval(night,x,neck+.044,nose-.127,.086,.149*blink,.17);
      light(0xffc749,x*1.16,neck+.051,nose-.156,.055,.109*blink,.122);
      oval(night,x*1.24,neck+.058,nose-.191,.052,.089*blink,.07);
      light(0xffffff,x*1.36,neck+.095,nose-.215,.021,.028*blink,.024);
      leaf(teal,x*.57,neck+.17,nose+.133,.117,.57*span,.51,.61,side*.51,-side*(.62+.11*sin(t*4)));
      for (let i=0;i<3;i++) {
        const z=(i-1)*.65;
        const {travel,lift}=footfall(p.distance,side,i);
        const a=travel/1.82;
        const dx=.49*side,dz=z-travel;
        // Convert a planted point on the curved path back into the body's frame.
        const fx=(dx+1.82)*cos(a)+z*sin(a)-1.82;
        const fz=z*cos(a)-(dx+1.82)*sin(a);
        const wx=p.x+size*(fx*cos(p.yaw)+fz*sin(p.yaw));
        const wz=p.z+size*(fz*cos(p.yaw)-fx*sin(p.yaw));
        const h=.072+(field.height(wx,wz)-floor)/size+lift*p.gait;
        hip.set(side*.28,y-.06,z);
        knee.set(side*.62,(y+h)*.57,z+(i===0?.23:-.25)+.39*(dz-z));
        foot.set(fx,h,fz);
        bone(skin,hip,knee,.158);
        bone(night,knee,foot,.087);
        oval(tint,knee.x,knee.y,knee.z,.116,.119,.112);
        oval(night,fx,h,fz,.105,.083,.185);
        light(teal,fx,h+.025,fz-.14,.071,.029,.067);
      }
    }
    for (let i=0;i<=9;i++) {
      const k=i/9,r=.135-.09*k;
      const x=k*.37*sin(t*2-k*3),h=y+.1+k*.26*cos(t*2.4-k*2);
      oval(skin,x,h,.85+k,r,r,.182);
      if (i===9) light(tint,x,h,1.91,.099,.11,.26);
    }
  };
}

function pollination(s,t) {
  const gust=s.weather==='Storm';
  return smoothstep(cos(t*(gust?.61:.96)),gust?-.2:.33,.85);
}

function orchid(s,{oval,light,leaf},field) {
  const y=field.height(s.x,s.z),tint=PIGMENT_COLORS[s.traits.pigment],span=s.traits.span/100;
  s.object.position.set(s.x,y,s.z);
  s.position.set(s.x,y+1.16,s.z);
  return (pose,t)=>{
    const wave=sin(t*2+s.z),brush=1-smoothstep(range(pose,s),1,4);
    const open=Math.max(brush,pollination(s,t));
    s.behavior=brush>.4?'Signalling':open>.55?'Pollination':'Unfurling';
    oval(0x25485d,0,.59,0,.106,.74,.106);
    for (let i=0;i<16;i++) {
      const low=i<7;
      const yaw=2.4*i;
      const tilt=low?1.27-.6*brush:.48+.67*open;
      leaf(low?0x16bfc1:tint,0,low?.14:1.07,0,low?.344:.256,
        span*(low?1.39:.99),.83,tilt+.086*sin(i+t*2),yaw);
    }
    oval(tint,0,1.14,0,.33,.32,.33);
    for (let i=0;i<9;i++) {
      const x=.17*cos(i*2.4),z=.17*sin(i*2.4);
      oval(0xf3b154,x,1.36,z,.018,.25,.018);
      const r=.044+.041*open;
      light(pearl,x,1.59+.04*wave,z,r,r,r);
    }
  };
}

function kitewing(s,{oval,light,leaf},field) {
  const tint=PIGMENT_COLORS[s.traits.pigment],span=s.traits.span/100;
  const ground=field.height(s.x,s.z);
  return (_,t)=>{
    const settle=pollination(s.flower,t),a=t*.86;
    const orbit=.13+(1-settle)*1.58;
    const flap=sin(14*t)*(1-settle*.87);
    s.behavior=settle>.8?'Sipping':s.weather==='Storm'?'Sheltering':'Circling';
    s.position.set(s.x+orbit*sin(a),ground+1.86+(1-settle)*(.96+.32*sin(t*3.44)),s.z+orbit*cos(a));
    s.object.position.copy(s.position);
    s.object.rotation.set(-.44*settle,a-PI/2,.19*sin(a),'YXZ');
    oval(night,0,0,0,.128,.143,.39);
    for (let i=0;i<7;i++) {
      const z=.19+.09*i;
      const w=.095-.008*i;
      light(i%2?teal:tint,0,.069*sin(4*t-i*.6),z,w,w,.089);
    }
    for (const side of sides) {
      for (let i=0;i<2;i++) {
        leaf(tint,.06*side,0,-.11+i*.22,.29,(1.13-i*.31)*span,.42,.23,
          side*(i*.87-.28),-side*(1.34+.75*flap-.31*settle-.17*i));
      }
      light(pearl,.092*side,.047,-.287,.048,.054,.068);
      oval(tint,.123*side,.057,-.398,.018,.018,.21,.27,-side*.36);
    }
  };
}

export function organismKit() {
  const materials=new Map();
  return {
    marking(bands) {
      if (!materials.has(bands)) materials.set(bands,veins(bands));
      this.veins=materials.get(bands);
    },
    ball:new THREE.SphereGeometry(1,12,8),blade:membrane(),
    lamp:new THREE.MeshBasicMaterial(),
    skin:new THREE.MeshPhongMaterial({specular:0x567182,shininess:32}),
  };
}

export function forestForms(scene,field,subjects) {
  const kit=organismKit(),builders={walker:harpback,moth:kitewing,fern:orchid};
  for (const s of subjects) {
    kit.marking(s.traits.bands);
    s.position=new THREE.Vector3();
    const parts=anatomy(s,kit);
    s.object.scale.setScalar(s.size);
    const animate=builders[s.key](s,parts,field);
    scene.add(s.object);
    s.update=(pose,t)=>{
      s.object.visible=range(s,pose)<62;
      if (!s.object.visible) return;
      parts.start();
      animate(pose,t);
      parts.finish();
    };
    s.object.visible=false;
  }
}
