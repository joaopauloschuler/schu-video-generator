import * as THREE from 'three';
import { cabinArt,both,ink,steel,white,gold,blue,cyan,seam,red,lamp,amber } from 'vidgen/space-cabin';
import { lampTexture,span } from 'vidgen/space-fittings';

function cabin({box,rod,part,sign},serial) {
  box(ink,[2.03,.48,4.08],[0,0,0]);
  box(white,[2.12,.24,4.25],[0,.23,0]);
  box(gold,[1.94,.76,2.14],[0,.63,-.81]);
  box(blue,[1.83,.66,1.9],[0,1.21,-.72]);
  box(ink,[1.75,.74,.13],[0,1.21,-1.78],[-.38,0,0]);
  box(white,[2.04,.13,2.04],[0,1.59,-.77]);
  box(ink,[1.62,.19,1.44],[0,1.73,-.73]);
  for (let i=0;i<7;i++) box(0x345da1,[1.55,.04,.18],[0,1.84,-1.32+.197*i]);
  box(steel,[1.69,.69,1.54],[0,.63,1.12]);
  box(gold,[1.75,.16,1.58],[0,1.02,1.12]);
  box(ink,[1.67,.49,.17],[0,.66,1.92]);
  sign(serial,1.13,.21,[0,.7,2.013]);
  box(ink,[2.31,.18,.26],[0,-.06,2.16]);
  for (const s of both) {
    const x=s*1.01;
    box(white,[.11,.86,2.01],[x,.73,-.8]);
    box(blue,[.07,.57,1.4],[1.08*x,1.08,-.78]);
    box(gold,[.16,.32,1.93],[x,.53,-.74]);
    box(steel,[.06,.04,.27],[1.1*x,.77,-.19]);
    rod(ink,[x,1.65,.19],[x,.61,.65],.083);
    rod(ink,[x,.61,.65],[x,.61,2.02],.083);
    box(red,[.31,.15,.095],[x*.84,.23,2.15]);
    box(lamp,[.46,.19,.074],[x*.72,.24,-2.15]);
    box(lamp,[.24,.14,.15],[x*.79,1.65,-1.8]);
    for (const z of [-1.47,0,1.47]) box(gold,[.81,.095,1.22],[x*1.24,.15,z]);
    for (let i=0;i<3;i++) box(white,[.84,.12,.26],[x,.12,.43+i*.34]);
    box(cyan,[.1,.09,1.2],[x,.9,1.29]);
  }
  rod(steel,[-.77,.92,1.65],[-.77,2.41,1.65],.046);
  part(amber,new THREE.CylinderGeometry(.09,.09,.2,12),[-.77,2.43,1.65]);
  box(white,[.69,.17,.15],[.12,1.85,.32]);
  box(cyan,[.36,.074,.09],[.12,1.87,.419]);
}
function tire({part,box}) {
  for (const [color,r,d] of [[seam,.568,.52],[steel,.395,.57],[ink,.303,.59],[gold,.207,.637]]) {
    part(color,new THREE.CylinderGeometry(r,r,d,22),[0,0,0],[0,0,Math.PI/2]);
  }
  for (let k=0;k<18;k++) {
    const a=k*Math.PI/9;
    const at=r=>[0,r*Math.cos(a),r*Math.sin(a)];
    box(0x233041,[.59,.08,.114],at(.57),[a,.2,0]);
    if (k%3===0) box(white,[.615,.06,.069],at(.257),[a,0,0]);
  }
}

/**
 * Six-wheel rover facing -Z, Y up. height(x,z) gives the ground elevation in metres.
 * Add object to the scene. update(seconds,{x,z,yaw,steer,speed,travel,lift}) sets an absolute
 * pose. Yaw in radians, steering -1..1, signed travel in metres (default speed in m/s × time).
 */
export function createRover({height=()=>0,glow,serial='NORTH • 06'}={}) {
  return chassis({height,glow,bodyName:'Trail cabin',bodyParts:parts=>cabin(parts,serial),
    wheelName:'Cleated wheel',tire,axles:[-1.47,0,1.47],halfTrack:1.36,radius:.61,ride:1.25,
    turn:z=>z*.266,lean:.00145});
}

function chassis({height,glow,bodyName,bodyParts,wheelName,tire,axles,halfTrack,radius,ride,turn,lean}) {
  const kit=cabinArt(),body=kit.build(bodyName,bodyParts),root=new THREE.Group();
  root.add(body);
  const axle=new THREE.Mesh(new THREE.CylinderGeometry(.125,.125,1,8),new THREE.MeshPhongMaterial({color:steel}));
  const shade=new THREE.Mesh(new THREE.PlaneGeometry(5.6,8).rotateX(-Math.PI/2),
    new THREE.MeshBasicMaterial({map:glow??lampTexture(),color:0x000000,depthWrite:false,transparent:true}));
  root.add(shade);
  const wheels=[];
  for (const s of both) for (const z of axles) {
    const wheel=kit.build(wheelName,tire),arm=axle.clone();
    root.add(wheel,arm);
    wheels.push({wheel,arm,x:halfTrack*s,z});
  }
  const link=new THREE.Vector3();
  function update(t=0,{x=0,z=0,yaw=0,steer=0,speed=0,travel=speed*t,lift=0,floating=false}={}) {
    const sin=Math.sin(yaw),cos=Math.cos(yaw);
    root.position.set(x,0,z);
    root.rotation.y=yaw;
    // Fit a plane to the tyre contacts, keeping each wheel on the actual terrain.
    let y=0,pitch=0,roll=0;
    shade.visible=!floating;
    for (const w of wheels) {
      w.arm.visible=w.wheel.visible=!floating;
      const h=height(x+w.x*cos+w.z*sin,z+w.z*cos-w.x*sin);
      y+=h/wheels.length;
      pitch-=Math.sign(w.z)*h/(4*axles.at(-1));
      roll+=Math.sign(w.x)*h/(wheels.length*halfTrack);
      w.wheel.position.set(w.x,h+radius+lift,w.z);
      w.wheel.rotation.set(-travel/radius,steer*turn(w.z),0,'YXZ');
    }
    body.position.y=y+ride+lift;
    body.rotation.set(Math.atan(pitch),0,Math.atan(roll)+steer*speed*lean);
    shade.position.y=y+.066;
    shade.material.opacity=1/(1+lift);
    shade.rotation.set(Math.atan(pitch),0,Math.atan(roll));
    for (const {x,z,arm,wheel} of wheels) {
      link.set(x*.49,-.14,z*.73).applyQuaternion(body.quaternion).add(body.position);
      span(arm,wheel.position,link);
    }
  }
  function dispose() {
    kit.dispose();
    axle.geometry.dispose();
    axle.material.dispose();
    shade.geometry.dispose();
    if (!glow) shade.material.map.dispose();
    shade.material.dispose();
  }
  update();
  return {object:root,update,dispose};
}

const vermilion=0xff3819,ivory=0xfff6e2;

/** Join bevelled cross sections from nose to tail. Each row gives z, half width, floor and roof. */
export function vehicleShell(sections) {
  const points=[],faces=[];
  for (const [z,w,lo,hi] of sections) {
    const i=points.length/3,mid=lo+.51*(hi-lo);
    points.push(-w,lo,z,w,lo,z,w,mid,z,.72*w,hi,z,-.72*w,hi,z,-w,mid,z);
    if (!i) continue;
    for (let j=0;j<6;j++) {
      const a=i+j,b=i+(j+1)%6;
      faces.push(a-6,b-6,b,b,a,a-6);
    }
  }
  const end=points.length/3-6;
  for (let i=1;i<=4;i++) faces.push(0,i+1,i,end,end+i,end+i+1);
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
  const skin=geometry.setIndex(faces).toNonIndexed();
  skin.computeVertexNormals();
  return skin;
}

function racerBody({part,box,rod,sign},serial) {
  const spine=[[-2.49,.74,-.23,.03],[-1.35,.82,-.28,.33],[-.69,1,-.28,.36],
    [.6,1.01,-.28,.39],[1.42,.79,-.24,.39],[2.25,.95,-.14,.27]];
  part(vermilion,vehicleShell(spine),[0,0,0]);
  part(ivory,vehicleShell(spine.map(([z,,lo,hi])=>[z,.15,lo,hi+.009])),[0,0,-.006]);
  part(0x153348,vehicleShell([[-1.28,.63,.31,.35],[-.46,.68,.32,.87],[.28,.65,.34,.89],
    [1.45,.52,.34,.42]]),[0,0,0]);
  box(ink,[1.72,.14,3.96],[0,-.29,-.23]);
  box(seam,[2.72,.09,.43],[0,-.245,-2.37]);
  box(ink,[1.94,.45,.12],[0,.036,2.25]);
  sign(serial,1.03,.185,[0,.03,2.315]);
  box(seam,[2.17,.12,.71],[0,-.21,2.02],[-.18,0,0]);
  for (let n=-3;n<=3;n++) box(ink,[.05,.18,.5],[.29*n,-.245,2.22],[-.19,0,0]);
  for (let n=0;n<5;n++) box(ink,[.78,.062,.094],[0,.853-n*.071,.46+n*.17],[.38,0,0]);
  box(vermilion,[.91,.065,.81],[0,.893,-.1],[-.03,0,0]);
  box(ivory,[.24,.071,.83],[0,.898,-.1],[-.03,0,0]);
  box(seam,[2.98,.087,.45],[0,.795,2.085],[-.17,0,0]);
  box(cyan,[2.94,.045,.051],[0,.823,2.309]);
  for (const s of both) {
    rod(ivory,[.49*s,.888,-.49],[.614*s,.345,-1.27],.033);
    rod(vermilion,[.449*s,.88,.27],[.59*s,.37,1.51],.063);
    box(ink,[.077,.71,.14],[.65*s,.48,2.01],[.29,0,0]);
    box(vermilion,[.1,.36,.69],[1.48*s,.78,2.06],[-.14,0,0]);
    box(amber,[.111,.059,.54],[1.48*s,.856,2.06],[-.14,0,0]);
    part(vermilion,vehicleShell([[-.94,.17,-.26,.12],[-.68,.31,-.26,.21],
      [.56,.34,-.26,.35],[.92,.22,-.26,.19]]),[s*1.07,0,0]);
    box(seam,[.11,.25,1.09],[s*1.34,-.036,.12],[-.055,0,0]);
    box(cyan,[.21,.048,1.78],[s*1.33,-.23,0]);
    for (let i=0;i<3;i++) box(ivory,[.1,.25,.056],[s*1.37,-.044,.21+i*.141],[-.42,0,0]);
    box(vermilion,[.58,.17,.4],[s*1.04,-.115,-2.345]);
    box(lamp,[.51,.084,.088],[s*1.04,-.064,-2.545]);
    box(red,[.75,.082,.071],[s*.77,.177,2.319]);
    for (let i=0;i<3;i++) box(red,[.059,.16,.068],[s*(.784+i*.133),.059,2.32],[0,0,-.42*s]);
  }
}

function racingTire({part,box}) {
  for (const [color,r,d] of [[seam,.43,.54],[ink,.293,.557],[steel,.263,.564],[seam,.23,.57],[vermilion,.098,.609]]) {
    part(color,new THREE.CylinderGeometry(r,r,d,32),[0,0,0],[0,0,Math.PI/2]);
  }
  for (const s of both) part(cyan,new THREE.TorusGeometry(.302,.014,5,32),[.269*s,0,0],[0,Math.PI/2,0]);
  for (let k=0;k<7;k++) {
    const a=2*Math.PI*k/7;
    box(ivory,[.59,.175,.034],[0,.168*Math.cos(a),.168*Math.sin(a)],[a+.24,0,0]);
  }
}

/** Four-wheel sprint car. Uses the same absolute pose, metres and axes as createRover. */
export function createRacer({height=()=>0,glow,serial='ARC • 04'}={}) {
  return chassis({height,glow,bodyName:'Sprint car',bodyParts:parts=>racerBody(parts,serial),
    wheelName:'Racing slick',tire:racingTire,axles:[-1.55,1.55],halfTrack:1.197,radius:.43,
    ride:.59,turn:z=>z<0?-.41:0,lean:.00083});
}

/** Timing gate and parking box on the same height field as the wheels. */
export function finishMarkers(kit,height,bounds) {
  const {x,z,halfWidth,halfLength}=bounds;
  return kit.build('Glass Lake finish',({box,sign})=>{
    const far=z-halfLength,near=z+halfLength;
    const top=Math.max(...both.map(s=>height(x+s*halfWidth,far)))+4.4;
    for (const s of both) {
      const edge=x+s*halfWidth,y=height(edge,far);
      box(amber,[.23,top-y,.23],[edge,(top+y)/2,far]);
      box(ink,[.24,1,.24],[edge,y+.5,far]);
      for (let i=0;i<4;i++) for (let j=0;j<3;j++) {
        box((i+j)%2?ink:lamp,[.46,.46,.12],[edge-s*(i+.5)*.46,top+.46-.46*j,far+.13]);
      }
      for (let i=far;i<near;i++) box(i%2?cyan:ink,[.24,.16,.91],[edge,height(edge,i+.5)+.06,i+.5]);
    }
    sign('PARK TO FINISH',2*halfWidth-3.68,1.38,[x,top,far+.13]);
    for (let i=-halfWidth;i<halfWidth;i+=.5) for (const end of [near,far]) {
      box(amber,[.51,.12,.21],[x+i+.25,height(x+i+.25,end)+.055,end]);
    }
  });
}
