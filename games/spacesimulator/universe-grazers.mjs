import { PIGMENT_COLORS } from './universe-journal.mjs';
import * as THREE from '../../src/vidgen/data/three/three.core.js';

const {sin,cos,PI,sqrt} = Math;
const tau=2*PI;

// One surface atlas for the entire herd. The fourth coordinate of anatomy
// controls how far each vertex moves as the animal opens its feeding fan.
export function grazerGeometry() {
  const positions=[], chart=[], indices=[];
  function surface(zone,rows,columns,point) {
    const start=positions.length/3;
    for (let i=0;i<=rows;i++) for (let j=0;j<=columns;j++) {
      const u=i/rows,v=j/columns;
      const [x,y,z,gape=0]=point(u,v);
      positions.push(x,y,z);
      chart.push(zone,u,v,gape);
      if (i && j) {
        const k=start+i*(columns+1)+j;
        indices.push(k-columns-2,k-1,k,k-columns-2,k,k-columns-1);
      }
    }
  }
  function oval(zone,x,y,z,w,h,d,gape=0) {
    surface(zone,14,24,(u,v)=>{
      const r=sin(PI*u);
      return [x+w*r*cos(tau*v),y+h*cos(PI*u),z+d*r*sin(tau*v),gape];
    });
  }
  // Tapered mantle, a ventral jaw and three ribbed gas chambers.
  surface(0,52,40,(u,v)=>{
    const r=sqrt(sin(u*PI))*(1.53-u);
    return [3.52*r*cos(v*tau),3.13*r*sin(v*tau)+.6*sin(PI*u),-10+21*u];
  });
  oval(0,0,-1.32,-6.64,3.03,.94,3.92,1);
  for (let j=-1;j<=1;j++) {
    surface(2,32,24,(u,v)=>{
      const r=sin(PI*u)**.7*(1+.045*sin(16*PI*u));
      return [j*1.88+1.43*r*cos(tau*v),2.28-j*j*.75+(3.4-j*j)*r*sin(tau*v),
        -6.4+13*u+1.4*j*j];
    });
  }
  for (const side of [-1,1]) {
    // Deep leading edge with fine rays extending through a scalloped sail.
    surface(1,54,28,(u,v)=>{
      const r=sin(PI*u)**.58;
      const sweep=sin(PI*u*1.62);
      return [side*(2.15+16*u),
        .52+sweep*1.7+.27*r*cos(v*tau)+.32*r*sin(u*tau*10)*Math.max(0,sin(v*tau)),
        -1+7*u+4*u*u+(7.7+.49*sin(20*PI*u))*r*sin(v*tau)];
    });
    // Low, forked stabilizers.
    surface(1,24,12,(u,v)=>{
      const r=sin(PI*u);
      return [side*(.7+7.8*u),-.82+1.56*sin(tau*u)+.16*r*cos(v*tau),
        4+9*u+3.68*r*sin(tau*v)];
    });
    // Filter comb. Splays open below the mouth in a spore column.
    surface(3,20,16,(u,v)=>[
      side*(1.1+2.27*sin(u*PI*.86)+1.82*v*u),-.22-1.12*u-.41*v,
      -5.9-5.84*u+3.85*u*v,u*(1.22-.68*v),
    ]);
    // Amber iris, polished pupil and two catchlights on each side.
    oval(4,side*3.29,.34,-6.08,.76,1.08,1.26);
    oval(5,side*3.75,.36,-6.27,.39,.79,.89);
    oval(6,side*4.03,.43,-6.34,.23,.6,.53);
    oval(7,side*4.22,.72,-6.55,.092,.187,.171);
    oval(7,side*4.24,.31,-6.09,.042,.073,.068);
    // Paired feelers end in luminous tips.
    surface(8,22,8,(u,v)=>[
      side*(2.43+1.9*sin(u*PI*.68)+.16*cos(tau*v)),1.05+2.5*u+.15*sin(tau*v),-6.18-5.42*u,
    ]);
    oval(7,side*4.03,3.55,-11.6,.25,.35,.43);
  }
  for (let j=-2;j<=2;j++) {
    surface(9,40,8,(u,v)=>{
      const r=.34*(1-u*.8)+.26*sin(u*PI*9)**12;
      return [j*(.88+2.1*u)+r*cos(tau*v),-.35+.92*cos(j+u*8)+r*sin(tau*v),
        5+u*(18-j*j*1.94)];
    });
  }
  const mesh=new THREE.BufferGeometry();
  mesh.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  mesh.setAttribute('anatomy',new THREE.Float32BufferAttribute(chart,4));
  mesh.setIndex(indices);
  mesh.computeVertexNormals();
  return mesh;
}

const vertexShader=`
  attribute vec4 anatomy;
  uniform float stroke, gape, span;
  varying vec3 world, n, local, part;
  void main() {
    vec3 p=position;
    local=p;
    part=anatomy.xyz;
    vec3 norm=normal;
    // The shoulder moves first, the wave travels through the flexible tips.
    if (part.x==1.) {
      float a=stroke-2.25*part.y-p.z*.058;
      p.x*=1.+(span-1.)*part.y;
      float spread=abs(p.x)-1.;
      float amp=spread*.28;
      p.y+=amp*sin(a);
      p.x*=1.-.048*part.y*sin(a)*sin(a);
      norm.x-=sign(p.x)*norm.y*(.28*sin(a)-.14*amp*cos(a));
    }
    if (part.x==2.) p.y+=.21*sin(stroke-.2*p.z)*part.y;
    if (part.x==9.) {
      float a=stroke-p.z*.44+local.x*.36;
      p.x+=part.y*2.84*sin(a);
      p.y+=part.y*2.25*cos(a*.81);
    }
    if (part.x>=4. && part.x<=7. && p.z>-9.) {
      float blink=pow(max(0.,cos(stroke*.6)),180.);
      p.y=mix(p.y,.34,.84*blink);
    }
    p.y-=gape*anatomy.w*2.08;
    p.x+=gape*anatomy.w*p.x*.19;
    p.y+=.36*sin(stroke*.9-p.z*.2);
    n=mat3(modelMatrix)*norm;
    world=(modelMatrix*vec4(p,1.)).xyz;
    gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
  }`;

const fragmentShader=`
  uniform float stroke, gape, young, bands;
  uniform vec3 crest;
  varying vec3 world, n, local, part;
  float lace(float a) {return pow(.5+.5*cos(a),14.);}
  void main() {
    vec3 eye=normalize(cameraPosition-world);
    vec3 N=normalize(n);
    if (dot(N,eye)<0.) N=-N;
    vec3 sun=normalize(vec3(-.53,.7,-.32));
    float edge=pow(1.-abs(dot(eye,N)),2.7);
    float diffuse=max(0.,dot(sun,N));
    float gloss=pow(max(0.,dot(N,normalize(eye+sun))),28.);
    float u=part.y, v=part.z, zone=part.x;
    vec3 ink=vec3(.012,.016,.076);
    vec3 jade=mix(vec3(.018,.37,.42),vec3(.11,.18,.62),young);
    vec3 light=mix(vec3(.12,1.,.91),vec3(.54,.82,1.),young);
    vec3 coral=mix(crest,crest.brg,.16*young);
    vec3 glow=vec3(0.);
    float wave=stroke*1.6-.65*local.z;
    vec3 skin=ink;
    if(zone<.5) {
      float stripe=local.y-.45*sin(local.z*.9);
      float band=exp(-2.8*abs(stripe+.34));
      float ripple=cos(1.65*local.z+1.42*local.y);
      skin=mix(jade,ink,smoothstep(-2.9,.8,stripe+.28*ripple));
      float freckle=lace(4.4*local.z+1.2*sin(local.y*3.))*lace(7.*stripe);
      glow=light*(.12+.07*sin(wave))*(band*3.+freckle*6.);
      skin+=vec3(.62,.71,.61)*(1.-smoothstep(-1.8,-.9,stripe));
    } else if(zone<1.5) {
      float chord=sin(v*6.283);
      float rays=lace(6.283*bands*u+.72*sin(chord*3.));
      float fine=lace(u*270.+2.3*chord);
      float rim=smoothstep(.52,.88,chord+.07*rays);
      float marks=lace(u*6.283*bands)*exp(-18.*abs(chord-.36));
      skin=mix(jade,ink,.36+.42*cos(chord*4.9+1.3*u));
      skin=mix(skin,coral,rim*.91);
      glow=light*(.15*rays+.052*fine+.19*pow(abs(chord),19.)+marks*1.6);
      glow+=jade*(.3+.28*sin(wave-6.*u));
    } else if(zone<2.5) {
      float ribs=lace(50.26*u+1.5*cos(v*6.28));
      float veins=lace(122.*v+.95*sin(u*19.));
      skin=mix(coral,ink,.4*ribs+.17*veins);
      glow=coral*(.36+.18*sin(wave)) + vec3(1.,.59,.18)*(.27*edge+.14*ribs);
    } else if(zone<3.5) {
      skin=jade;
      glow=light*lace(85.*u)*(.43+gape)+coral*v*.67;
    } else if(zone<4.5) glow=jade*.18;
    else if(zone<5.5) glow=vec3(1.6,.64,.09);
    else if(zone<6.5) skin=ink*.23;
    else if(zone<7.5) glow=vec3(1.8);
    else if(zone<8.5) glow=jade*.51;
    else {
      float beads=pow(.5-.5*cos(u*56.55),9.);
      glow=mix(jade*.64,light*1.8,beads)*(.72+.46*sin(wave+u*4.));
    }
    vec3 color=skin*(vec3(.42,.55,.73)+vec3(1.2,.94,.74)*diffuse);
    color+=glow+edge*(jade*.49+vec3(.12,.14,.21))+gloss*vec3(.8,.72,.63);
    float fog=smoothstep(66.,435.,distance(world,cameraPosition));
    gl_FragColor=vec4(mix(color,vec3(.82,.43,.22),fog*.93),1.);
    #include <colorspace_fragment>
  }`;

export function skyGrazers(scene,herd) {
  const geometry=grazerGeometry();
  return herd.map(g=>{
    const uniforms={
      stroke:{value:0},gape:{value:0},young:{value:Number(g.young)},
      span:{value:1},bands:{value:10},crest:{value:new THREE.Color(0xff8447)},
    };
    const material=new THREE.ShaderMaterial({vertexShader,fragmentShader,uniforms,side:THREE.DoubleSide});
    const object=new THREE.Mesh(geometry,material);
    object.scale.setScalar(g.size);
    scene.add(object);
    function evolve({bands,pigment,span}) {
      uniforms.span.value=span/100;
      uniforms.bands.value=bands;
      uniforms.crest.value.setHex(PIGMENT_COLORS[pigment]);
    }
    return {object,evolve,update() {
      object.position.set(g.x,g.y,g.z);
      object.rotation.set(.08*Math.sin(g.stroke)-g.gape*.17,-g.yaw,g.roll,'YXZ');
      uniforms.stroke.value=g.stroke;
      uniforms.gape.value=g.gape;
    }};
  });
}
