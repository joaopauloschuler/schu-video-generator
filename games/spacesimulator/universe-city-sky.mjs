import * as THREE from 'three';
import { ringProfile } from 'vidgen/space-bodies';
import { ICE_BELT,solarWorks } from './universe-heavens.mjs';
import { weatherTile } from './proxima-dusk.mjs';
import { daylight } from './universe-city-plan.mjs';

const sky = `
  varying vec3 ray;
  uniform sampler2D field;
  uniform float t, day, noon, air, cloud, twin, storm, flash;
  #ifdef ICE_RING
    uniform sampler2D belt;
    vec3 ring(vec3 c,vec3 d,float gap) {
      float plane=dot(d,vec3(-.45,1.,.39));
      float u=.5+plane/.117;
      vec4 ice=texture2D(belt,vec2(u,.5));
      float tau=ice.a*smoothstep(0.,.13,d.y);
      vec3 scatter=ice.rgb*(.71+.39*day);
      scatter+=vec3(1.,.47,.17)*exp(-gap*5.)*day;
      return mix(c,scatter,tau);
    }
  #endif
  uniform vec3 primary, companion, haze;

  vec3 star(vec3 d,vec3 center,float radius,vec3 tint) {
    float r=distance(d,center)/radius;
    float edge=max(0.,r-1.);
    vec2 p=(d.xy-center.xy)/radius;
    vec4 cells=texture2D(field,.42*p/(1.+edge)+.001*t);
    float heat=.45*cells.a+.35*cells.r+.2*cells.b;
    float limb=smoothstep(.92,1.,r);
    vec3 c=tint*(.25*exp(-edge*1.35)+.68*exp(-edge*7.)*(heat+.55));
    vec3 disk=vec3(1.78,.66,.16)+tint*(.73*heat+.16*limb);
    disk+=mix(vec3(.02,.015,.01),vec3(.38,.33,.17),smoothstep(.04,.28,d.y));
    return c+disk*(1.-smoothstep(.987,1.014,r));
  }
  void main() {
    vec3 d=normalize(ray);
    float h=max(0.,d.y), gap=distance(d,primary);
    float dusk=day*(1.-noon);
    vec3 blue=mix(vec3(.19,.066,.083),vec3(.018,.21,.54),air);
    vec3 high=mix(vec3(.003,.006,.034),mix(vec3(.064,.038,.17),blue,noon),day);
    vec3 c=mix(high,haze,exp(-6.2*h));
    c+=vec3(.47,.044,.028)*dusk*exp(-28.*abs(h-.095));
    c+=mix(vec3(.68,.122,.042),vec3(.9,.53,.27),noon)*day*exp(-gap*2.9);
    vec2 skyUV=d.xz/(.115+h)+t*vec2(.0031,0.);
    vec4 mass=texture2D(field,.116*skyUV);
    vec4 cirrus=texture2D(field,.53*skyUV+.18*mass.ra);
    float density=smoothstep(.39,.78,mass.g*.61+cirrus.a*.32+cirrus.b*.14);
    c+=vec3(.013,.033,.089)*mass.r;
    #ifdef ICE_RING
      c=ring(c,d,gap);
    #endif
    c+=star(d,primary,mix(.043,.087,twin),vec3(1.,.21,.044));
    if (twin>.5) c+=star(d,companion,.034,vec3(1.,.9,.59));
    // Two cloud decks pick up the illuminated undersides of distant banks.
    vec3 vapor=mix(vec3(.008,.016,.067),mix(vec3(.27,.094,.165),vec3(.86,.85,.86),noon),day);
    vapor+=vec3(1.28,.4,.095)*dusk*exp(-2.*gap)*(1.2-density*.65);
    c=mix(c,vapor,density*cloud*(.52+.39*smoothstep(.12,.26,gap)));
    vec2 grid=d.xz/(1.+h)*345.;
    float dust=fract(sin(dot(floor(grid),vec2(47.31,18.75)))*6654.18);
    float pin=smoothstep(.986,1.,dust)*(1.-smoothstep(.04,.44,length(fract(grid)-.5)));
    c+=pin*(1.-day)*smoothstep(.045,.32,h);
    float band=.216+.062*sin(d.x*6.+d.z*3.+t*.1)+.045*sin(d.x*15.+t*.08);
    float veil=texture2D(field,vec2(1.4*d.x+.87*d.z+t*.015,h*.26)).b;
    c+=vec3(.029,.56,.39)*(1.-day)*veil*exp(-abs(h-band)*13.)*smoothstep(-.025,.058,h-band);
    c=mix(c,vec3(.056,.079,.122)*(.22+day)*(mass.r+cirrus.g),storm*(.44+.42*density));
    c+=flash*vec3(.24,.28,.39);
    gl_FragColor=vec4(c,1.);
    #include <colorspace_fragment>
  }`;

// Sample the same gaps and ice optical depths the planet shader uses in orbit.
function beltTexture() {
  const rows=ringProfile(ICE_BELT.seed,ICE_BELT);
  const data=new Uint8Array(rows.length*4);
  rows.forEach(([r,g,b,depth],i)=>{
    data.set([r,g,b,1-Math.exp(-depth*1.61)].map(v=>Math.min(255,v*255)),4*i);
  });
  const map=new THREE.DataTexture(data,rows.length,1);
  map.minFilter=THREE.LinearMipmapLinearFilter;
  map.magFilter=THREE.LinearFilter;
  map.generateMipmaps=map.needsUpdate=true;
  return map;
}

// The terrain, water and sky all sample the same Proxima weather field.
export function citySky(scene,plan) {
  scene.fog=new THREE.FogExp2(0x975368,.00192);
  const field=weatherTile();
  const uniforms={
    t:{value:0},day:{value:0},noon:{value:0},field:{value:field},haze:{value:scene.fog.color},
    primary:{value:new THREE.Vector3()},companion:{value:new THREE.Vector3()},
    air:{value:Math.min(1,plan.growth*1.3)},twin:{value:plan.world==='proxima'?1:0},
    storm:{value:0},flash:{value:0},cloud:{value:plan.report.phase>=1?.57+plan.growth*.32:.22},
  };
  const {stellar}=plan.report;
  const collectors=solarWorks(scene,stellar?.swarm,true);
  if (stellar?.ring?.online) uniforms.belt={value:beltTexture()};
  const dome=new THREE.Mesh(new THREE.SphereGeometry(3200,32,20),new THREE.ShaderMaterial({
    defines:uniforms.belt?{ICE_RING:1}:{},uniforms,side:THREE.BackSide,depthWrite:false,fragmentShader:sky,
    vertexShader:`
      varying vec3 ray;
      void main(){
        ray=position;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
  }));
  dome.renderOrder=4;
  const key=new THREE.DirectionalLight();
  const rim=new THREE.DirectionalLight(0x95cdff);
  rim.position.set(1,.64,.43);
  const fill=new THREE.HemisphereLight(0xd2dcff,0xb48787);
  key.castShadow=true;
  key.shadow.autoUpdate=false;
  key.shadow.mapSize.set(1024,1024);
  Object.assign(key.shadow.camera,{left:-133,right:133,top:133,bottom:-133,near:12,far:520});
  key.shadow.camera.updateProjectionMatrix();
  key.shadow.normalBias=.076;
  key.shadow.bias=-.00026;
  scene.add(key,rim,fill,dome);
  const blue=new THREE.Color(0x94cff5),dust=new THREE.Color(0xffcb9e);
  const night=new THREE.Color(0x1d3162),evening=new THREE.Color(0xee845d);
  const amber=new THREE.Color(0xff9751),white=new THREE.Color(0xffebc8);
  let previous;
  return { uniforms, dome, update(camera,light,elapsed,t) {
    const {primary,companion,day,noon}=daylight(plan.world,light,elapsed);
    dome.position.copy(camera.position);
    uniforms.t.value=t;
    uniforms.day.value=day;
    uniforms.noon.value=noon;
    uniforms.primary.value.fromArray(primary).normalize();
    uniforms.companion.value.fromArray(companion).normalize();
    collectors?.update(uniforms.primary.value,uniforms.twin.value?.087:.043,t,camera.position);
    scene.fog.color.copy(night).lerp(evening,day).lerp(dust,noon).lerp(blue,noon*uniforms.air.value);
    const altitude=noon>.5?.85:.37;
    if (previous!==altitude) {
      previous=altitude;
      key.position.set(-.38,altitude,-1).setLength(260);
      key.shadow.needsUpdate=true;
    }
    key.intensity=day*4.33;
    key.color.copy(amber).lerp(white,noon);
    rim.intensity=.64+day*.82;
    fill.intensity=.61+day*1.04;
    return day;
  }, dispose() {
    uniforms.belt?.value.dispose();
    field.dispose();
    key.shadow.dispose();
  }};
}
