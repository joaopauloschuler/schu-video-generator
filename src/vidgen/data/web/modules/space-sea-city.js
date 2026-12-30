import { rng } from './music-time.js';

const {sin,cos,PI}=Math;
const tau=PI*2;
const brass=0xca8550,bronze=0x725049,shell=0x23556e,enamel=0x10284a;
const aqua=0x32fff0,gold=0xffac42,pearl=0xfff0be;
const sides=[-1,1];

function construction(THREE,scene,glow) {
  const metal=new THREE.MeshPhongMaterial({specular:0x779aaa,shininess:41});
  const lit=new THREE.MeshBasicMaterial(),windows=new THREE.MeshBasicMaterial();
  const batches=new Map(),shape=new THREE.Object3D(),color=new THREE.Color(),lamps=[],tints=[];
  const forms={
    arch:new THREE.TorusGeometry(1,.053,6,48),bead:new THREE.SphereGeometry(1,14,8),
    block:new THREE.BoxGeometry(),shaft:new THREE.CylinderGeometry(.37,1,1,12),
    rock:new THREE.DodecahedronGeometry(),twig:new THREE.CylinderGeometry(.41,1,1,5),
    cup:new THREE.LatheGeometry([[0,0],[.58,.09],[.96,.28],[1,.35],[.87,.42],
      [.69,.48],[.47,.65],[.34,.9],[0,1]].map(([x,y])=>new THREE.Vector2(x,y)),18),
  };
  function add(type,finish,x,y,z,w,h,d,rx=0,ry=0,rz=0,material=metal) {
    const key=type+material.id;
    if (!batches.has(key)) batches.set(key,{type,material,list:[]});
    shape.position.set(x,y,z);
    shape.rotation.set(rx,ry,rz,'YXZ');
    shape.scale.set(w,h,d);
    shape.updateMatrix();
    batches.get(key).list.push([shape.matrix.clone(),finish]);
  }
  function halo(tint,x,y,z) {
    lamps.push(x,y,z);
    tints.push(...color.setHex(tint).toArray());
  }
  function ring(tint,x,y,z,r,finish=metal) {
    add('arch',tint,x,y,z,r,r,r,PI/2,0,0,finish);
  }
  function finish() {
    for (const {type,material,list} of batches.values()) {
      const mesh=new THREE.InstancedMesh(forms[type],material,list.length);
      list.forEach(([matrix,tint],i)=>{
        mesh.setMatrixAt(i,matrix);
        mesh.setColorAt(i,color.setHex(tint));
      });
      scene.add(mesh);
    }
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.Float32BufferAttribute(lamps,3));
    geometry.setAttribute('color',new THREE.Float32BufferAttribute(tints,3));
    const bloom=new THREE.PointsMaterial({map:glow,transparent:true,depthWrite:false,
      blending:THREE.AdditiveBlending,vertexColors:true,size:6.3});
    scene.add(new THREE.Points(geometry,bloom));
    batches.clear();
    return (open,pulse)=>{
      windows.color.setScalar(.054+open*(1.05+.88*pulse));
      bloom.opacity=.28+open*(.4+.27*pulse);
    };
  }
  return {add,ring,lit,windows,halo,finish};
}

function spires(art,districtCount,random) {
  const {add,ring,lit,windows,halo}=art;
  function tower(x,y,z,r,levels) {
    add('shaft',shell,x,(y-44)/2,z,r*.94,y+44,r*.94);
    for (let i=0;i<levels;i++) {
      const h=y-i*1.53*r,w=r*(1-.14*i);
      add('cup',i%2?shell:enamel,x,h,z,w,w*1.72,w);
      ring(brass,x,h+.46*w,z,w);
      ring(i%2?gold:aqua,x,h+.65*w,z,.956*w,windows);
      for (let j=0;j<13;j++) {
        const a=j*tau/13;
        const px=x+.739*w*sin(a),pz=z+.739*w*cos(a);
        add('block',j%3?gold:pearl,px,h+.83*w,pz,.084*w,.36*w,.17*w,-.31,a,0,windows);
      }
    }
    add('bead',brass,x,y+1.23*r,z,.53*r,.67*r,.53*r);
    ring(aqua,x,y+1.49*r,z,.48*r,lit);
    add('shaft',brass,x,y+2.22*r,z,.107*r,1.21*r,.107*r);
    add('bead',aqua,x,y+2.86*r,z,.096*r,.185*r,.096*r,0,0,0,lit);
    halo(aqua,x,y+2.84*r,z);
  }
  for (const side of sides) {
    tower(side*10.4,-23,-16.8,1.92,5);
    tower(side*14.8,-20,-22,2.7,4);
    tower(side*15.1,-31,-11,1.7,4);
    for (let j=0;j<districtCount;j++) {
      const x=side*(4+random()*36);
      tower(x,-35+random()*16,-28-random()*26,1.12+random()*1.93,2);
    }
    // Suspended paths between the lamp court and the lower terraces.
    for (let j=0;j<24;j++) {
      const x=side*(4.75+j*.51),z=-16.5+j*.21;
      const y=-32.3-2.48*sin(j*.115);
      const tilt=-side*.48*cos(j*.115);
      add('block',bronze,x,y,z,.59,.38,1.06,0,-side*.39,tilt);
      for (const h of [0,1]) add('block',h?gold:aqua,x,y+.16+h*.44,z+.46,.64,.066,.092,0,-side*.39,tilt,windows);
      if (!(j%3)) {
        add('twig',brass,x,y+.52,z+.46,.069,1.12,.069);
        halo(gold,x,y+1.12,z+.46);
      }
    }
  }
}

function reef(art,random,overhang) {
  const {add,lit,halo}=art;
  for (const side of sides) {
    for (let j=0;j<110;j++) {
      const x=(20+random()*17)*side,z=-35+100*random(),height=6+random()*14;
      add('rock',shell,x,-43,z,4.23,height,5.2,.19,j,.12);
      if (overhang && j%2) add('rock',enamel,x,-4,z,4.19,height*.52,4.17,.17,j,.09);
    }
  }
  for (let i=0;i<340;i++) {
    const z=-17+random()*74;
    const x=(i%2?-1:1)*(random()*18+1.8);
    const y=-42+random()*1.6;
    const large=Math.abs(x)>14;
    const w=.57+random()*(large?1.43:.66),h=w*(large?6.81:2.6);
    const tint=[0xff658b,0xffb951,0x29fbdf,0xa484ff][i%4];
    add('rock',enamel,x,y,z,w*1.33,h*.55,w,.22,z,.13);
    for (let j=-2;j<=2;j++) {
      const tilt=large?-.15*Math.sign(x)+.1*j:.24*j+.14*sin(i);
      const length=h*(1+random()*.33-.12*Math.abs(j));
      const dx=length*sin(tilt),dy=length*cos(tilt);
      add('twig',tint,x-dx*.5,y+dy*.5,z+j*.19,w*.13,length,w*.11,0,0,tilt);
      add('bead',tint,x-dx,y+dy,z+j*.19,.113*w,.34*w,.116*w,0,0,tilt,lit);
      if (!j) halo(tint,x-dx,y+dy,z);
    }
  }
}

function lantern(THREE,scene,art,glow) {
  const {add,ring,lit,windows}=art;
  const y=-27.36,z=-17;
  add('cup',shell,0,-44,z,6.43,12,6.43);
  for (let i=0;i<4;i++) ring(i%2?gold:brass,0,-37-i*1.05,z,4.83+i*.5,i%2?windows:undefined);
  for (const [r,d,tint,finish] of [[6.31,0,shell],[6.01,.25,brass],[5.71,.47,aqua,lit],
    [5.42,.3,enamel],[4.83,.13,brass],[4.49,.37,gold,windows],[3.67,0,shell],[3.27,.68,brass]]) {
    add('arch',tint,0,y,z+d,r,r,r,0,0,0,finish);
  }
  add('bead',enamel,0,y,z-.7,5.6,5.6,.91);
  for (let i=0;i<48;i++) {
    const a=i*tau/48,dx=sin(a),dy=cos(a);
    add('block',i%3?brass:pearl,dx*5.16,y+dy*5.16,z+.61,.078,i%3?.44:.84,.16,0,0,-a,i%3?undefined:lit);
    if (!(i%3)) {
      add('bead',brass,dx*6.45,y+dy*6.45,z,.34,1.27,.49,0,0,-a-.35);
      add('bead',gold,dx*6.59,y+dy*6.59,z+.38,.153,.76,.19,0,0,-a-.35,windows);
    }
  }
  const iris=new THREE.Group();
  scene.add(iris);
  iris.position.set(0,y,z+.65);
  const blades=new THREE.InstancedMesh(new THREE.SphereGeometry(1,18,10),
    new THREE.MeshPhongMaterial({specular:0x47f8ef,shininess:25}),14);
  iris.add(blades);
  const blade=new THREE.Object3D(),color=new THREE.Color();
  const heart=new THREE.Mesh(new THREE.SphereGeometry(1,32,16),new THREE.MeshBasicMaterial());
  const flare=new THREE.Sprite(new THREE.SpriteMaterial({map:glow,transparent:true,depthWrite:false,
    blending:THREE.AdditiveBlending}));
  heart.position.set(0,y,z+.9);
  flare.position.set(0,y,z+3.21);
  scene.add(heart,flare);
  const nodes=[];
  for (let i=-2;i<=2;i++) {
    const a=i*.32,dx=4.71*sin(a),dy=y+4.71*cos(a);
    add('bead',bronze,dx,dy,z+.91,.62,.62,.51);
    const bulb=new THREE.Mesh(new THREE.SphereGeometry(.43,18,12),new THREE.MeshBasicMaterial());
    bulb.position.set(dx,dy,z+1.21);
    scene.add(bulb);
    nodes.push(bulb);
  }
  return (t,open,pulse,count,tint)=>{
    iris.rotation.z=.14*t+open*1.29;
    for (let i=0;i<blades.count;i++) {
      const a=i*tau/blades.count,r=2.41+.71*open;
      blade.position.set(r*sin(a),r*cos(a),0);
      blade.scale.set(.68,2.23,.26);
      blade.rotation.set(0,.33,-a+.42+open*.59,'ZXY');
      blade.updateMatrix();
      blades.setMatrixAt(i,blade.matrix);
      blades.setColorAt(i,color.setHex(i%2?brass:shell));
    }
    blades.instanceMatrix.needsUpdate=blades.instanceColor.needsUpdate=true;
    heart.material.color.setHex(tint).multiplyScalar(.52+open+pulse);
    heart.scale.setScalar(.49+1.58*open+.23*pulse);
    flare.material.color.setHex(tint);
    flare.scale.setScalar(6+open*10+pulse*2);
    for (const [i,n] of nodes.entries()) n.material.color.setHex(i<count?pearl:enamel).multiplyScalar(1+pulse);
  };
}

/** The lake answers the flowers with a train of evenly spaced flashes. */
export function reply(t,count) {
  const phase=t%8;
  return phase<count ? sin(phase*PI)**6 : 0;
}

/** Build the submerged district. Animate it from a dive pose, the greeting pulse count and absolute seconds. */
export function createSeaCity(THREE,scene,{world,districtCount,response,overhang=true},glow) {
  const art=construction(THREE,scene,glow),random=rng(world==='mars'?733:385);
  spires(art,districtCount,random);
  reef(art,random,overhang);
  const eye=lantern(THREE,scene,art,glow),illuminate=art.finish();
  return (c,greeting,t,tint=aqua)=>{
    const open=c.litAt===null?0:THREE.MathUtils.smoothstep(c.seconds-c.litAt,0,2.5);
    const recent=c.sent && c.seconds-c.sentAt<8;
    const count=recent && greeting?c.sent:greeting||c.response||response;
    const pulse=reply(recent?c.seconds-c.sentAt:t,count);
    eye(t,open,pulse,count,tint);
    illuminate(open,pulse);
    return count;
  };
}
