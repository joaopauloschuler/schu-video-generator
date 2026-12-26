import * as THREE from 'three';
import { noiseTile } from 'vidgen/space-clouds';
import { rng } from 'vidgen/music-time';

const {smoothstep}=THREE.MathUtils;

// Raised lots on a shelf, with an inlet on the sunward side. Denser sampling
// at the shore keeps the relief close to street scale without a tiled horizon.
function island(plan) {
  const {at}=noiseTile();
  const red=plan.world==='mars', ridge=['tharsis','dusk'].includes(plan.site);
  const offset=red?.31:.82, variety=ridge?.67:.1;
  return (x,z)=>{
    const edge=Math.max(plan.west-x,x-plan.east,plan.north-z,z-plan.south);
    if (edge<7) return 0;
    const d=Math.hypot(x,z);
    const [a,b,,c]=at(offset+x*.0011,variety+z*.0011);
    const [u,v,w]=at(x*.0064,z*.0064);
    const base=smoothstep(edge,7,36);
    const channel=smoothstep(x-z+110*a+38*u,33,130);
    const hills=smoothstep(d,175,382);
    const ranges=smoothstep(d,277,531);
    const crags=.74-Math.abs(a-c)*.84;
    const mesa=red?smoothstep(b+.18*u,.55,.79):.76*crags+.6*b-.29;
    const relief=(mesa+.2*v+.18*u+.087*w)*(ridge?108:86);
    // Cut a low pass between the two ranges so both suns reach the water.
    const pass=smoothstep(Math.abs(x+.18*d),35,212);
    const peak=(.31+.69*pass)*relief;
    return base*((b-.5)*24+(v-.5)*7+1-14*channel+(hills-ranges)*17+peak*ranges);
  };
}

function shelf(scene,plan,height,uniforms) {
  const count=156;
  const geometry=new THREE.PlaneGeometry(2,2,count,count).rotateX(-Math.PI/2);
  const pos=geometry.attributes.position;
  const stretch=v=>205*v+1050*v**5;
  for (let i=0;i<pos.count;i++) {
    const x=stretch(pos.getX(i)),z=stretch(pos.getZ(i));
    pos.setXYZ(i,x,height(x,z),z);
  }
  geometry.computeVertexNormals();
  const material=new THREE.MeshLambertMaterial();
  material.onBeforeCompile=shader=>{
    Object.assign(shader.uniforms,uniforms,{
      grass:{value:plan.report.phase>=3?(.65+plan.growth*.35):0},
      sea:{value:plan.report.phase>=2?1:0},
    });
    shader.vertexShader='varying vec3 ground;\n'+shader.vertexShader
      .replace('#include <begin_vertex>','#include <begin_vertex>\n ground=position;');
    shader.fragmentShader=`
      varying vec3 ground;
      uniform sampler2D field;
      uniform float twin,grass,sea;
    `+shader.fragmentShader.replace('#include <map_fragment>',`
      vec2 uv=ground.xz+ground.y*vec2(.17,-.43);
      vec4 bed=texture2D(field,uv*.004);
      vec4 chips=texture2D(field,uv*.037+.1*bed.ra);
      vec4 sand=texture2D(field,uv*.46+.09*chips.bg);
      float cut=abs(chips.a-.63+chips.g*.17);
      vec3 rust=mix(vec3(.49,.19,.091),vec3(.19,.107,.126),twin);
      vec3 stone=mix(rust,vec3(.065,.056,.079),smoothstep(.32,.85,bed.a+.25*chips.r));
      float ice=smoothstep(.45,.85,bed.r+ground.y*.002+.19*chips.b);
      stone=mix(stone,vec3(.47,.64,.81),twin*ice*ice);
      float strata=.75+.25*sin(ground.y*2.+bed.g*6.+chips.b*2.);
      stone*=mix(1.,strata,smoothstep(1.,12.,ground.y));
      vec3 moss=mix(vec3(.023,.147,.051),vec3(.33,.49,.059),bed.g*chips.r*1.5);
      float bank=1.-smoothstep(-1.3,.42,ground.y);
      stone=mix(stone,moss,grass*(1.-smoothstep(18.,50.,ground.y))*smoothstep(.12,.37,bed.g+.18*chips.r));
      stone=mix(stone,vec3(.51,.493,.28),sea*bank);
      diffuseColor.rgb=stone*(.32+.5*chips.b+.49*sand.g+.37*sand.b)*(.81+.19*smoothstep(.0,.032,cut));
    `).replace('#include <normal_fragment_maps>',`
      vec2 ripple=(sand.ra-.5)*.32+(chips.rg-.5)*.44;
      normal=normalize(normal+mat3(viewMatrix)*vec3(ripple.x,0.,ripple.y));
    `);
  };
  const land=new THREE.Mesh(geometry,material);
  land.receiveShadow=true;
  scene.add(land);
}

function water(scene,uniforms) {
  const sea=new THREE.Mesh(new THREE.PlaneGeometry(2100,2100).rotateX(-Math.PI/2),
    new THREE.ShaderMaterial({
      uniforms,
      vertexShader:`
        varying vec3 water;
        void main() {
          water=(modelMatrix*vec4(position,1.)).xyz;
          gl_Position=projectionMatrix*viewMatrix*vec4(water,1.);
        }`,
      fragmentShader:`
        varying vec3 water;
        uniform sampler2D field;
        uniform float t,day,noon,twin;
        uniform vec3 primary,companion,haze;
        float path(vec3 r,vec3 sun) {
          float x=length(r.xz-sun.xz);
          float y=abs(r.y-sun.y);
          return exp(-x*12.-y*3.)+2.5*exp(-x*55.-y*9.);
        }
        void main(){
          vec3 dir=normalize(water-cameraPosition);
          vec2 p=water.xz*vec2(.022,.083);
          vec4 waves=texture2D(field,p+.012*t);
          vec4 foam=texture2D(field,p*2.9+waves.rg*.085-.024*t);
          vec2 ripple=.23*(waves.ra-.5)+.145*(foam.bg-.5);
          vec3 r=reflect(dir,normalize(vec3(ripple.x,1.,ripple.y)));
          float fresnel=pow(1.-abs(dir.y),3.);
          vec3 c=mix(vec3(.006,.042,.126),vec3(.017,.43,.47),day*(.59+.6*waves.a));
          c=mix(c,haze,(.21+.47*fresnel)*(.81+.32*foam.b));
          c+=day*(path(r,primary)+twin*.6*path(r,companion))*mix(vec3(1.7,.49,.085),vec3(1.),noon);
          c=mix(c,haze,smoothstep(290.,900.,distance(water,cameraPosition)));
          gl_FragColor=vec4(c,1.);
          #include <colorspace_fragment>
        }`,
    }));
  sea.position.y=-1.65;
  scene.add(sea);
}

export function cityLand(scene,plan,uniforms,art) {
  const height=island(plan), random=rng(plan.world==='mars'?781:239);
  shelf(scene,plan,height,uniforms);
  if (plan.report.phase>=2) water(scene,uniforms);
  const trees=plan.report.phase>=4;
  const seedling=plan.report.phase===3;
  // Tree stands begin as ground cover and spread across the uplands.
  for (let i=0;i<2800;i++) {
    const a=random()*Math.PI*2,d=31+random()**1.35*334;
    const x=d*Math.sin(a),z=d*Math.cos(a);
    const h=height(x,z);
    const s=random();
    if (x>plan.west-5 && x<plan.east+5 && z>plan.north-5 && z<plan.south+5) continue;
    if (plan.report.phase>=2 && h<-.98) continue;
    if ((trees||seedling) && h<26 && s>.21) {
      const size=trees?2+6*s:.55+.63*s;
      art.pine(x,h,z,size,i%3);
    } else if (s>.55) {
      const w=.19+2.8*s**8;
      art.rock(x,h-.21*w,z,w,i%2?0x805444:0x534452);
    }
  }
}
