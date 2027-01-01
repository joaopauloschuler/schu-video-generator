import * as THREE from 'three';
import { createPlanarReflection, PLANAR_GLSL } from 'vidgen/planet-water';
import { noiseTile } from 'vidgen/space-clouds';
import { rng } from 'vidgen/music-time';

import { surfaceField,INLET,WATER,nearTrail } from './universe-surface.mjs';
import { mirrorFootprint,MIRROR_HEAT } from './universe-stellar.mjs';
import { meadow } from './universe-forest.mjs';
import { forestView } from './universe-forest-view.mjs';
import { trailLandmarks } from './universe-trail.mjs';

const climate=`
  uniform vec4 focusArea;
  uniform float ambientC,heatK,irrigation;
  uniform vec3 lake;
  float focusAt(vec2 p) {
    float d=distance(p,focusArea.xy);
    return clamp((focusArea.z+focusArea.w-d)/focusArea.w,0.,1.);
  }
  float groundC(float gain) { return ambientC+gain*heatK; }
`;

function shelf(scene,plan,field,uniforms) {
  const geometry=new THREE.PlaneGeometry(2,2,field.n,field.n);
  geometry.attributes.position.array.set(field.positions);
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
      ${climate}
      uniform float twin,grass,sea,power;
      uniform vec4 lamps;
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
      float gain=focusAt(ground.xz);
      float snowLine=max(1.,groundC(gain)*3.+29.);
      float snow=smoothstep(snowLine-9.,snowLine+7.,ground.y+17.*(bed.b-.5)+10.*(chips.g-.5));
      float moisture=irrigation*(1.-smoothstep(55.,96.,distance(lake.xy,ground.xz)));
      stone=mix(stone,moss,moisture*smoothstep(.2,.55,bed.g+.18*chips.r));
      stone=mix(stone,vec3(.72,.84,.97),snow*.94);
      diffuseColor.rgb=stone*(.32+.5*chips.b+.49*sand.g+.37*sand.b)*(.81+.19*smoothstep(.0,.032,cut));
    `).replace('#include <normal_fragment_maps>',`
      vec2 ripple=(sand.ra-.5)*.32+(chips.rg-.5)*.44;
      normal=normalize(normal+mat3(viewMatrix)*vec3(ripple.x,0.,ripple.y));
    `).replace('#include <opaque_fragment>',`
      outgoingLight+=gain*vec3(.79,.34,.078)*(.17+stone);
      vec2 delta=ground.xz-lamps.xy;
      float lengthwise=dot(delta,lamps.zw);
      float side=abs(dot(delta,vec2(lamps.w,-lamps.z)));
      float cone=1.-smoothstep(.26,.43,abs(side-.92)/max(.01,lengthwise));
      outgoingLight+=vec3(1.,.84,.61)*power*cone*smoothstep(1.,4.,lengthwise)*(1.-smoothstep(4.,31.,lengthwise));
      #include <opaque_fragment>
    `);
  };
  const land=new THREE.Mesh(geometry,material);
  land.receiveShadow=true;
  scene.add(land);
}

function water(scene,uniforms,field,dome) {
  const mirror=createPlanarReflection({level:WATER,dome});
  const wet=p=>field.wet(p.x,p.z)&&!field.frozenAt(p.x,p.z);
  const size=field.ocean?2100:INLET.radius*2.7;
  const sea=new THREE.Mesh(new THREE.PlaneGeometry(size,size).rotateX(-Math.PI/2),
    new THREE.ShaderMaterial({
      uniforms:{...uniforms,...mirror.uniforms},
      vertexShader:`
        varying vec3 water;
        void main() {
          water=(modelMatrix*vec4(position,1.)).xyz;
          gl_Position=projectionMatrix*viewMatrix*vec4(water,1.);
        }`,
      fragmentShader:`
        varying vec3 water;
        ${PLANAR_GLSL}
        uniform sampler2D field;
        uniform float t,day,noon,twin;
        ${climate}
        uniform vec3 primary,companion,haze;
        float path(vec3 r,vec3 sun) {
          float x=length(r.xz-sun.xz);
          float y=abs(r.y-sun.y);
          return exp(-x*12.-y*3.)+2.5*exp(-x*55.-y*9.);
        }
        void main(){
          if (distance(lake.xy,water.xz)>lake.z) discard;
          vec3 dir=normalize(water-cameraPosition);
          vec2 p=water.xz*vec2(.022,.083);
          vec4 waves=texture2D(field,p+.012*t);
          vec4 foam=texture2D(field,p*2.9+waves.rg*.085-.024*t);
          vec2 ripple=.23*(waves.ra-.5)+.145*(foam.bg-.5);
          vec3 r=reflect(dir,normalize(vec3(ripple.x,1.,ripple.y)));
          float fresnel=pow(1.-abs(dir.y),3.);
          vec3 c=mix(vec3(.006,.042,.126),vec3(.017,.43,.47),day*(.59+.6*waves.a));
          vec3 sky=planarLight(haze,water-cameraPosition,ripple*.057);
          c=mix(c,sky,(.21+.47*fresnel)*(.81+.32*foam.b));
          c+=day*(path(r,primary)+twin*.6*path(r,companion))*mix(vec3(1.7,.49,.085),vec3(1.),noon);
          float gain=focusAt(water.xz);
          float fill=irrigation*(1.-smoothstep(52.,63.,distance(lake.xy,water.xz)));
          c+=fill*vec3(.016,.38,.37)*(.2+.8*waves.b);
          if (groundC(gain)<=0.) {
            vec4 pane=texture2D(field,water.xz*.029);
            vec4 grain=texture2D(field,water.xz*.22);
            float fissure=abs(pane.a-.49+.08*(grain.g-.5));
            float crack=1.-smoothstep(.003,.016,fissure);
            vec3 ice=mix(vec3(.037,.16,.28),vec3(.49,.81,.9),pane.r*grain.a+crack*.42);
            c=ice*(.27+.83*day)+.28*haze*fresnel+day*path(reflect(dir,vec3(0.,1.,0.)),primary)*.53;
          }
          c+=gain*vec3(.62,.31,.07)*(.15+.75*foam.b);
          c=mix(c,haze,smoothstep(290.,900.,distance(water,cameraPosition)));
          gl_FragColor=vec4(c,1.);
          #include <colorspace_fragment>
        }`,
    }));
  sea.position.set(field.ocean?0:INLET.x,WATER,field.ocean?0:INLET.z);
  scene.add(sea);
  sea.material.addEventListener('dispose',mirror.dispose);
  return (renderer,camera)=>mirror.update(renderer,scene,camera,wet,sea);
}

export function cityLand(scene,plan,uniforms,art,dome) {
  const field=surfaceField(plan,noiseTile().at), random=rng(plan.world==='mars'?781:239);
  const aim=mirrorFootprint(plan.report.stellar?.target);
  Object.assign(uniforms,{
    lamps:{value:new THREE.Vector4()},power:{value:0},
    focusArea:{value:aim?new THREE.Vector4(aim.x,aim.z,aim.radius,aim.edge):new THREE.Vector4(0,0,-2,1)},
    ambientC:{value:field.ambient},heatK:{value:MIRROR_HEAT},irrigation:{value:Number(field.reservoir)},
    lake:{value:new THREE.Vector3(INLET.x,INLET.z,field.ocean?2000:81)},
  });
  shelf(scene,plan,field,uniforms);
  const reflect=water(scene,uniforms,field,dome);
  const forest=forestView(scene,plan,field,art);
  const update=trailLandmarks(scene,art,plan,field,forest);
  const trees=plan.report.phase>=4;
  const seedling=plan.report.phase===3;
  // Tree stands begin as ground cover and spread across the uplands.
  for (let i=0;i<2800;i++) {
    const a=random()*Math.PI*2,d=31+random()**1.35*334;
    const x=d*Math.sin(a),z=d*Math.cos(a);
    const h=field.bed(x,z);
    const s=random();
    if (x>plan.west-5 && x<plan.east+5 && z>plan.north-5 && z<plan.south+5) continue;
    if (field.wet(x,z)||meadow({x,z})||nearTrail({x,z})) continue;
    if ((trees||seedling) && h<26 && s>.21) {
      const size=trees?2+6*s:.55+.63*s;
      art.pine(x,h,z,size,i%3);
      if (trees) field.obstacle(x,z,size*.079);
    } else if (s>.55) {
      const w=.19+2.8*s**8;
      art.rock(x,h-.21*w,z,w,i%2?0x805444:0x534452);
      if (w>.92) field.obstacle(x,z,w*.86);
    }
  }
  return {field,update,forest,reflect};
}
