import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { flashLevel, noiseTile } from 'vidgen/space-clouds';
import { stormSky } from './storm-sky.mjs';
import { BASIN, PLUMES } from './universe-cloud-flight.mjs';

const {sin,cos,PI}=Math;
const {smoothstep,euclideanModulo:wrap}=THREE.MathUtils;

// Bake relief and optical depth from vidgen's cloud tile once, including
// self-shadowing on the lee side of each billow.
let bankData;
export function bankTexture() {
  const {size,data}=noiseTile();
  if (!bankData) {
    const depth=new Float32Array(size*size);
    const sample=(x,y,c)=>data[4*((x&255)+size*(y&255))+c]/255;
    for (let y=0;y<size;y++) for (let x=0;x<size;x++) {
      const r=Math.hypot((x-128)/128,(y-128)/128);
      depth[y*size+x]=.30-r*r+.45*sample(x,y,1)+.25*sample(x,y,2)
        +.16*sample(x*2,y*2,2)+.07*sample(x*4,y*4,0);
    }
    bankData=new Uint8Array(data.length);
    for (let y=1;y<size-1;y++) for (let x=1;x<size-1;x++) {
      const i=y*size+x, d=depth[i];
      if (d<0) continue;
      let shade=0;
      for (const n of [2,5,11,21,42]) {
        if (x>n && y+n<size) shade=Math.max(shade,(depth[i+n*(size-1)]-d)/Math.sqrt(n));
      }
      const lit=smoothstep((y-.35*x)/220+.6-3*shade,.1,1.22);
      bankData.set([lit*255,255*(1-smoothstep(d,0,.24)),sample(x,y,0)*255,
        255*smoothstep(d,0,.32)*smoothstep(Math.min(x,y,255-x,255-y),0,12)],i*4);
    }
  }
  const map=new THREE.DataTexture(bankData,size,size);
  map.magFilter=THREE.LinearFilter;
  map.minFilter=THREE.LinearMipmapLinearFilter;
  map.generateMipmaps=true;
  map.needsUpdate=true;
  return map;
}

function banks(scene,rand) {
  const clouds=[];
  function bank(x,y,z,width,height,storm) {
    clouds.push({x,y,z,width,height,storm,drift:rand()*6.28,tilt:(rand()-.5)*.56});
  }
  for (let i=0;i<15;i++) {
    const a=i*2*PI/15+.14;
    const high=i%4===1 || i===12;
    const x=BASIN.x+535*sin(a),z=BASIN.z-535*cos(a);
    const top=high?230:rand()*92-18;
    for (let j=0;j<(high?16:9);j++) {
      const h=rand()*(top+104)-104;
      bank(x+210*(rand()-.5)+h*.32,h,z+140*(rand()-.5),300+rand()*180-h*.38,
        112+rand()*169,high?1:0);
    }
  }
  for (let i=0;i<110;i++) {
    const a=rand()*PI*2,r=rand()*430;
    bank(BASIN.x+r*sin(a),-137+rand()*54,BASIN.z+r*cos(a),116+rand()*201,67+rand()*70,0);
  }
  // Lower shelves outline the flight corridor. Leave the spore columns open.
  for (const plume of PLUMES) {
    for (let j=0;j<8;j++) {
      const a=PI*j/4;
      bank(plume.x+61*sin(a),-46-rand()*20,plume.z+56*cos(a),76+rand()*61,42+rand()*39,0);
    }
  }
  const uniforms={atlas:{value:bankTexture()},flash:{value:0}};
  const material=new THREE.ShaderMaterial({
    transparent:true,depthWrite:false,uniforms,
    vertexShader:`
      varying vec2 tex;
      varying float storm, distanceFade;
      void main() {
        vec4 p=modelViewMatrix*vec4(instanceMatrix[3].xyz,1.);
        storm=instanceMatrix[2][2];
        distanceFade=smoothstep(18.,92.,-p.z)*(1.-.45*smoothstep(550.,1050.,-p.z));
        p.xy+=mat2(instanceMatrix)*position.xy;
        tex=uv;
        gl_Position=projectionMatrix*p;
      }`,
    fragmentShader:`
      uniform sampler2D atlas;
      uniform float flash;
      varying vec2 tex;
      varying float storm, distanceFade;
      void main() {
        vec4 relief=texture2D(atlas,tex);
        vec3 shadow=mix(vec3(.22,.091,.088),vec3(.063,.05,.12),storm);
        vec3 gold=mix(vec3(1.,.58,.237),vec3(.65,.39,.27),storm);
        vec3 light=mix(shadow,gold,relief.r);
        light+=vec3(.51,.4,.27)*smoothstep(.68,1.,relief.r);
        light+=vec3(.35,.235,.10)*relief.g*relief.r+relief.b*.043;
        light+=flash*vec3(.26,.34,.53)*storm;
        gl_FragColor=vec4(light,relief.a*distanceFade*.92);
        #include <colorspace_fragment>
      }`,
  });
  const field=new THREE.InstancedMesh(new THREE.PlaneGeometry(),material,clouds.length);
  field.frustumCulled=false;
  field.renderOrder=-6;
  field.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  scene.add(field);
  const matrix=new THREE.Matrix4(), point=new THREE.Vector3();
  return (s,camera,flash)=>{
    uniforms.flash.value=flash;
    for (const b of clouds) {
      b.east=b.x+21*sin(b.drift+s.elapsed*.082);
      b.depth=point.set(b.east,b.y,b.z).applyMatrix4(camera.matrixWorldInverse).z;
    }
    clouds.sort((a,b)=>a.depth-b.depth);
    clouds.forEach((b,i)=>{
      const c=cos(b.tilt),d=sin(b.tilt);
      matrix.set(c*b.width,-d*b.height,0,b.east, d*b.width,c*b.height,0,b.y, 0,0,b.storm,b.z, 0,0,0,1);
      field.setMatrixAt(i,matrix);
    });
    field.instanceMatrix.needsUpdate=true;
  };
}

function storms(scene,rand) {
  const lines=[];
  function branch(x,y,z,n) {
    for (let i=0;i<n;i++) {
      lines.push(x,y,z);
      x+=26*(rand()-.5);
      y-=5+rand()*7;
      z+=15*(rand()-.5);
      lines.push(x,y,z);
      if (n>8 && i%6===3) branch(x,y,z,7);
    }
  }
  branch(0,182,0,34);
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(lines,3));
  const bolt=new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({
    color:0xebfbff,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,
  }));
  bolt.visible=false;
  scene.add(bolt);
  return t=>{
    const age=t%6.8,a=[1,5,9,12][Math.floor(t/6.8)%4]*2*PI/15+.14;
    const flash=flashLevel(age,1);
    bolt.visible=flash>.01;
    bolt.position.set(BASIN.x+405*sin(a),0,BASIN.z-405*cos(a));
    bolt.material.opacity=Math.min(1,flash*2.2);
    return flash;
  };
}

function spores(scene,rand) {
  const seeds=[];
  for (const {x,z} of PLUMES) {
    for (let j=0;j<214;j++) {
      const a=rand()*2*PI;
      seeds.push(x,rand()*148,z,a,5+rand()*26,rand());
    }
  }
  const geometry=new THREE.BufferGeometry();
  const interleaved=new THREE.InterleavedBuffer(new Float32Array(seeds),6);
  geometry.setAttribute('position',new THREE.InterleavedBufferAttribute(interleaved,3,0));
  geometry.setAttribute('swirl',new THREE.InterleavedBufferAttribute(interleaved,3,3));
  const uniforms={time:{value:0},size:{value:0}};
  const material=new THREE.ShaderMaterial({
    uniforms,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,
    vertexShader:`
      uniform float time,size;
      attribute vec3 swirl;
      varying vec3 color;
      void main() {
        float y=mod(position.y+time*(6.+swirl.z*7.),148.)-60.;
        float a=swirl.x+.045*y+time*.21;
        vec3 p=vec3(position.x+cos(a)*swirl.y,y,position.z+sin(a)*swirl.y);
        vec4 m=modelViewMatrix*vec4(p,1.);
        float fade=smoothstep(0.,28.,min(y+60.,88.-y))*(1.-smoothstep(84.,245.,-m.z));
        color=mix(vec3(.13,1.,.86),vec3(1.,.62,.21),swirl.z)*fade;
        gl_PointSize=clamp(size*(.11+swirl.z*.39)/max(1.,-m.z),1.,23.);
        gl_Position=projectionMatrix*m;
      }`,
    fragmentShader:`
      varying vec3 color;
      void main() {
        vec2 p=gl_PointCoord-.5;
        float r=length(p*vec2(1.,.53));
        gl_FragColor=vec4(color,.81*(1.-smoothstep(.02,.29,r)));
        #include <colorspace_fragment>
      }`,
  });
  const motes=new THREE.Points(geometry,material);
  motes.frustumCulled=false;
  scene.add(motes);
  return (t,height)=>{uniforms.time.value=t; uniforms.size.value=height;};
}

function wind(scene,rand) {
  const trails=Array.from({length:240},()=>[rand()*150,rand()*130,rand()*150]);
  const geometry=new THREE.BufferGeometry();
  const vertices=new THREE.BufferAttribute(new Float32Array(trails.length*6),3);
  geometry.setAttribute('position',vertices);
  const dust=new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({
    color:0xfff7d5,transparent:true,depthWrite:false,opacity:.34,
  }));
  dust.frustumCulled=false;
  scene.add(dust);
  return s=>{
    trails.forEach(([a,b,c],i)=>{
      const x=s.x+wrap(a+11*s.elapsed-s.x,150)-75;
      const y=s.y+wrap(b-s.y,130)-65;
      const z=s.z+wrap(c-s.z,150)-75;
      vertices.setXYZ(i*2,x,y,z);
      vertices.setXYZ(i*2+1,x+(11-s.vx)*.093,y+(s.air.rise-s.vy)*.093,z-s.vz*.093);
    });
    vertices.needsUpdate=true;
  };
}

export function cloudWeather(scene) {
  const rand=rng(731),sky=stormSky(scene),clouds=banks(scene,rand),lightning=storms(scene,rand);
  const plumes=spores(scene,rand),streams=wind(scene,rand);
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  return (s,camera,height)=>{
    const flash=reduced?0:lightning(s.elapsed+3.7);
    const deep=smoothstep(-s.y,14,98);
    sky({saturn:true,x:s.x,elapsed:s.elapsed*.085-s.z/56.7},camera,deep,flash*.31);
    clouds(s,camera,flash);
    plumes(s.elapsed,height);
    streams(s);
  };
}
