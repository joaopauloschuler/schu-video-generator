import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { evolution,PIGMENT_COLORS } from './universe-journal.mjs';
import { anatomy,organismKit } from './universe-forest-forms.mjs';
import { focusSubject } from './universe-forest-view.mjs';
import { reply } from './universe-forest.mjs';

const {sin,cos,PI}=Math;
const {smoothstep}=THREE.MathUtils;
const shell=0x17375e,ink=0x070d23,mint=0x48ffea,pearl=0xffefad;
const sides=[-1,1];

function mason(s,{oval,light,bone,leaf},tint,small) {
  const {span,bands}=s.traits;
  const a=new THREE.Vector3(),b=a.clone();
  return (c,t,welcome,pulse)=>{
    const side=small?1:-1;
    const phase=t*(small?2.7:1.85)+side;
    const beat=sin(phase);
    const x=side*(6.75-2.74*welcome+.53*cos(t*.74));
    const z=-9.2+2.36*welcome+.58*sin(t*.74);
    const y=-29.3-(small?1.27:0)+.39*sin(phase-.5)+.62*sin(t*.88+side);
    s.position.set(x,y,z);
    s.object.rotation.set(.12*sin(phase),Math.atan2(c.x-x,c.z-z)+.27*cos(t*.83),.14*beat,'YXZ');
    s.behavior=pulse>.26?'Passing light':welcome>.5?'Greeting':beat>0?'Pulsing':'Drifting';
    const width=(.905+.062*beat)*span/100;
    oval(shell,0,.35,0,width,.89-.052*beat,.87);
    oval(0x114f68,0,-.02,.13,.82,.57,.86);
    // A vaulted comb above the eyes. Its luminous ribs carry the family pattern.
    for (let i=0;i<bands;i++) {
      const u=i/(bands-1)*2-1,r=Math.sqrt(1-u*u*.93);
      const h=.97*r;
      oval(tint,u*width,.47,-.1,.07,h,.91*r,.21);
      light(pulse>.44?pearl:tint,u*width,.47+h-.03,.13,.06,.12,.08);
    }
    for (const j of sides) {
      const x=j*.396;
      oval(ink,x,.11,.84,.313,.358,.211);
      light(pulse>.44?pearl:mint,x,.11,.972,.217,.266,.101);
      oval(ink,x,.11,1.019,.167,.204,.076);
      light(0xffffff,x+.054,.198,1.1,.062,.059,.028);
      light(pearl,x-.048,.06,1.091,.022,.023,.013);
      for (let k=0;k<3;k++) {
        leaf(k===1?mint:tint,j*width*.67,.25,-.18,.24,1.28*span/100,.64,
          -.83-k*.22,-j*.3,-j*(.99+k*.46+.33*beat));
      }
    }
    // The two longer feelers curl towards the lamp. A delayed wave travels down every arm.
    for (let arm=0;arm<8;arm++) {
      const angle=arm*PI/4,long=arm===2 || arm===6;
      const radial=.45+.15*cos(angle);
      a.set(sin(angle)*radial,-.24,cos(angle)*radial);
      for (let k=1;k<=10;k++) {
        const u=k*.1,phaseLag=phase-3.35*u+arm*.54;
        const twist=angle+.35*u*sin(phaseLag);
        const r=radial+u*(.32+.25*sin(phaseLag)+(long?.34:0));
        const y=-.24-u*(long?2.27:1.52)+u*u*(.27*sin(phaseLag)+welcome*(long?1.28:.34));
        b.set(r*sin(twist),y,r*cos(twist)+u*u*welcome*(long?.93:0));
        bone(arm%2?shell:tint,a,b,.147-.096*u);
        if (k%3===1) {
          const size=(k===10?.09:.043)*(1+1.14*pulse);
          light(k===10?pearl:mint,b.x,b.y,b.z+.062,size,size,size);
        }
        a.copy(b);
      }
    }
  };
}

function ray(s,{oval,light,leaf},tint,approach) {
  const {span,bands}=s.traits;
  return (_,t)=>{
    const turn=.37*t+(approach?PI:0),stroke=t*2.26;
    const x=8.7*sin(turn),z=(approach?24:-11.5)+3.1*cos(turn);
    const y=(approach?-16:-23.5)+.68*sin(stroke)+.41*cos(turn*3);
    s.position.set(x,y,z);
    s.object.rotation.set(.13*sin(stroke),Math.atan2(cos(turn),-.36*sin(turn)),.24*cos(turn),'YXZ');
    s.behavior=sin(stroke)>.25?'Downstroke':'Gliding';
    oval(shell,0,0,0,.61,.36,1.7);
    oval(0x85c6d2,0,-.144,.32,.58,.24,1.33);
    for (const side of sides) {
      light(pearl,.41*side,.1,1.12,.135,.107,.195);
      for (let i=0;i<4;i++) {
        const a=sin(stroke-.47*i);
        leaf(i===0?mint:tint,side*.13,0,.83-.4*i,.49,span*(.023-.003*i),.44,
          -.45-i*.27,-side*.42,-side*(1.5+.41*a));
      }
    }
    for (let i=0;i<bands;i++) {
      const u=i/(bands-1),z=1.1-2.38*u;
      light(tint,0,.27*Math.sqrt(1-z*z*.28),z,.48-.16*u,.109,.042);
    }
    for (let i=0;i<17;i++) {
      const u=i/16,x=.39*u*sin(stroke-4*u),r=.11-.075*u;
      oval(shell,x,.39*u*cos(stroke-4*u),-1.28-1.87*u,r,r,.154);
    }
  };
}

export function seaLife(scene,sea) {
  const kit=organismKit();
  return [mason,mason,ray,ray].map((builder,i)=>{
    const artisan=builder===mason,small=i===1;
    const lineage=artisan?sea.lineage:sea.world+'-ray';
    const traits=artisan?sea.traits:evolution(lineage,sea.month,sea.pressure);
    const s={
      lineage,traits,kind:artisan?'Pearl mason':'Prism ray',stage:small?'Juvenile':'Adult',
      radius:artisan?(small?1.58:2.34):3.14,reach:artisan?22:26,pressure:sea.pressure,
    };
    kit.marking(traits.bands);
    const parts=anatomy(s,kit,artisan?110:30,artisan?66:24);
    s.position=s.object.position;
    s.object.scale.setScalar(small?.68:1);
    scene.add(s.object);
    const animate=builder(s,parts,PIGMENT_COLORS[traits.pigment],i%2===1);
    s.update=(c,t,signal)=>{
      const welcome=c.litAt===null?(c.matched?.42:0):smoothstep(c.seconds-c.litAt,0,2.65);
      const elapsed=c.seconds-c.sentAt;
      const pulse=reply(Math.max(0,(elapsed<8?elapsed:t)-.48*i),signal);
      parts.start();
      animate(c,t,welcome,pulse);
      parts.finish();
    };
    return s;
  });
}

export function aimDive(c,camera,aspect) {
  camera.aspect=aspect;
  if (c.watch) {
    camera.position.set(c.x,c.y+.67,c.z);
    return focusSubject(camera,c.watch);
  }
  const narrow=smoothstep(1.23-aspect,0,.86);
  camera.fov=57+39*narrow;
  camera.rotation.set(c.pitch,c.yaw,0,'YXZ');
  camera.position.set(c.x,c.y,c.z);
  camera.translateZ(4.87+narrow*.86);
  camera.translateY(1.42+narrow*.65);
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}
