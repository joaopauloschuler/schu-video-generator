// Small instanced stands of fir and broadleaf trees, and clumps of grass.
import * as THREE from "three";
import {rng, smoothstep} from "vidgen/music-time";
import {clamp, noise} from "./planet-noise.js";
import {scatter, shadowDisks} from "./planet-scatter.js";

// A folded bough carries two rows of sprays. Mipmaps merge the needles into
// clumps in the distance, keeping the same silhouette in every camera.
function firNeedles(seed) {
  const size = 128, pixels = new Uint8Array(size*size*4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const edge = Math.abs(x/(size-1)*2-1), v = y/(size-1);
    const clump = noise(x,y,0,11,seed), tuft = noise(x,y,0,3,seed+1), tip = noise(x,y,0,1,seed+2);
    const spray = Math.sin(51*v-16*edge+2.2*clump+tuft);
    const fill = 1.28-.9*edge-.48*v-.36*smoothstep(.76,1,v)+.23*spray+.24*clump+.26*tuft+.31*tip;
    const light = clamp(.64+.1*spray+.22*clump+.18*tuft+.28*tip);
    const i = (y*size+x)*4;
    pixels[i] = pixels[i+1] = pixels[i+2] = 255*light;
    pixels[i+3] = 255*clamp(fill);
  }
  const texture = new THREE.DataTexture(pixels,size,size);
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = texture.needsUpdate = true;
  return texture;
}

function plantGeometry(kind,seed,violet) {
  const random = rng(seed), vertices = [], colors = [], uv = [];
  function vertex([x,y,z],rgb,k,u = .5,v = 0) {
    vertices.push(x,y,z);
    if (kind === "fir") uv.push(u,v);
    if (violet) colors.push(rgb[1]*1.38*k,rgb[2]*.79*k,(rgb[1]*3.2+rgb[0]*.2)*k);
    else for (const v of rgb) colors.push(v*k);
  }
  function crown(x,y,z,w,h,sides,rgb,top) {
    const rim = [];
    for (let j = 0; j < sides; j++) {
      const angle = j*2*Math.PI/sides;
      const r = w*(.74+.45*random());
      rim.push([x+r*Math.cos(angle),y+h*(random()-.5)*.22,z+r*Math.sin(angle)]);
    }
    for (let j = 0; j < sides; j++) {
      const a = rim[j], b = rim[(j+1)%sides], light = .64+.41*random();
      vertex(a,rgb,light);
      vertex([x,y+h,z],rgb,top);
      vertex(b,rgb,light);
      vertex(a,rgb,.36);
      vertex(b,rgb,.36);
      vertex([x,y-.27*h,z],rgb,.24);
    }
  }
  function boughs(level) {
    const needles = [.106+.009*level,.249+.022*level,.092+.009*level];
    for (let j = 0; j < 8; j++) {
      const a = (j+level*.41+.31*random())*Math.PI*2/8;
      const h = .27+.097*level+.056*random(), w = (.27-.03*level)*(.77+.49*random());
      const drop = .022+w*(.12+.21*random()), light = 1.13+.85*random();
      const end = (angle,rise,r) => [w*r*Math.cos(angle),h+rise,w*r*Math.sin(angle)];
      const root = [0,h,0], tip = end(a,-drop,1);
      for (const side of [-1,1]) {
        const inner = end(a+side*.99,-.13,.31);
        const outer = end(a+side*(.49+.3*random()),-drop-.34*w,.93);
        const u = side < 0 ? 0 : 1;
        vertex(root,needles,.74,.5,0);
        vertex(inner,needles,.47,u,0);
        vertex(outer,needles,1,u,1);
        vertex(root,needles,.74,.5,0);
        vertex(outer,needles,1,u,1);
        vertex(tip,needles,light,.5,1);
      }
    }
  }
  if (kind === "grass") {
    for (let i = 0; i < 13; i++) {
      const x = random()-.5, z = random()-.5;
      const leaf = [.21+.15*random(),.35+.1*random(),.047];
      vertex([x,-.14,z],leaf,.14);
      vertex([x*1.5+.32,.43+.56*random(),z*1.7],leaf,1.52);
      vertex([x+.14,-.14,z+.13],leaf,.33);
    }
  } else {
    if (kind === "fir") {
      // The highest branch can start at 1.005 above ground.
      crown(0,-.068,0,.018,1.075,6,[.18,.098,.052],.72);
      for (let j = 0; j < 8; j++) boughs(j);
    } else {
      crown(0,-.068,0,.032,.87,6,[.122,.065,.032],.72);
      for (let j = 0; j < 7; j++) {
        const r = j === 6 ? 0 : .206;
        const angle = j*Math.PI/3;
        crown(r*Math.cos(angle),.72-.86*r+.097*random(),r*Math.sin(angle),.264,.24,7,
          [.052+.023*random(),.159+.055*random(),.028],1.36);
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
  geometry.setAttribute("color",new THREE.Float32BufferAttribute(colors,3));
  if (uv.length) geometry.setAttribute("uv",new THREE.Float32BufferAttribute(uv,2));
  geometry.computeVertexNormals();
  return geometry;
}

const shadowWidth = .29, shadowLength = .61, shadowOffset = .24;

// Trees write depth even during a fade. Offset the screen-door pattern by a
// fixed component of each tree's basis so overlapping crowns fill different pixels.
function treeFade(shader) {
  const varying = "varying vec4 vTreeFade;\n";
  shader.vertexShader = varying+"attribute float coverage;\n"+shader.vertexShader.replace(
    "#include <color_vertex>", "#include <color_vertex>\nvTreeFade = vec4(coverage,instanceMatrix[0].x,position.xz);");
  shader.fragmentShader = varying+shader.fragmentShader.replace("#include <color_fragment>",`
    #include <color_fragment>
    #ifdef OPAQUE
      if (vTreeFade.x < 1.) {
        float grain = fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715)));
        if (fract(52.9829189*grain+vTreeFade.y) >= vTreeFade.x) discard;
      }
    #else
      // The trunk stays rooted in the same disk as the sun shadow.
      vec2 foot = vTreeFade.zw * vec2(${shadowWidth},${shadowLength}) + vec2(0.,${shadowOffset});
      float contact = .92 * (1.-smoothstep(.018,.15,length(foot)));
      diffuseColor.a = max(diffuseColor.a,contact) * vTreeFade.x;
    #endif
  `);
}

/** Camera-relative instances, distributed by the terrain's forest and grass weights. */
export function createVegetation(world) {
  const object = new THREE.Group();
  const material = new THREE.MeshLambertMaterial({vertexColors:true,side:THREE.DoubleSide});
  const violet = world.vegetation === "violet";
  const batch = (kind,skin = material,count = 1024) => new THREE.InstancedMesh(plantGeometry(kind,world.seed,violet),skin,count);
  const needles = material.clone();
  needles.map = firNeedles(world.seed);
  needles.alphaTest = .43;
  const fir = batch("fir",needles), broadleaf = batch("broadleaf"), grass = batch("grass",material.clone(),2600);
  const shadow = shadowDisks(world,1024);
  for (const mesh of [fir,broadleaf,shadow]) {
    const coverage = new THREE.InstancedBufferAttribute(new Float32Array(mesh.instanceMatrix.count),1);
    mesh.geometry.setAttribute("coverage",coverage.setUsage(THREE.DynamicDrawUsage));
    mesh.material.onBeforeCompile = treeFade;
  }
  object.add(fir,broadleaf,grass,shadow);
  for (const mesh of object.children) mesh.frustumCulled = false;
  const dummy = new THREE.Object3D(), foot = new THREE.Vector3(), vertical = new THREE.Vector3(0,1,0);
  const tint = new THREE.Color(), across = new THREE.Vector3(), away = new THREE.Vector3();
  const projection = new THREE.Matrix4();

  function stand(size,count,tree) {
    const range = size*1.6;
    let last, nearby;
    return function update(eye,sun,altitude) {
      if (altitude > range) return;
      const cell = foot.toArray().map(v => Math.floor(v/size));
      if (last !== cell.join()) {
        nearby = [];
        last = cell.join();
        scatter(world.seed+size,world.radius,cell,size,count,(at,random) => {
          nearby.push({at,probability:random(),spin:6.283*random(),size:(tree ? 15 : .26)*(.39+random()),
            tone:.63+random()*.73,aspect:.72+random()*.54});
        });
      }
      for (const p of nearby) {
        if (p.hidden || p.at.distanceToSquared(foot) > range*range) continue;
        if (!p.base) {
          p.up = p.at.clone().normalize();
          const direction = p.up.toArray();
          const s = world.surface(direction);
          if (s.depth || s.graded || p.probability >= (tree ? s.forest : s.grass)) {
            p.hidden = true;
            continue;
          }
          p.mesh = tree ? Math.abs(p.up.y) > .56 ? fir : broadleaf : grass;
          p.tone *= tree ? 1.25-.45*s.forest : .75+.41*s.grass;
          p.base = p.up.clone().multiplyScalar(world.radius+s.height);
          if (tree) p.normal = new THREE.Vector3(...world.ground(direction,2).normal);
          dummy.quaternion.setFromUnitVectors(vertical,p.up);
          dummy.rotateY(p.spin);
          dummy.scale.set(p.size*p.aspect,p.size,p.size*p.aspect);
          p.transform = new THREE.Matrix4().compose(p.base,dummy.quaternion,dummy.scale);
        }
        const mesh = p.mesh, distance = p.base.distanceTo(eye);
        // Clear the default 12 m chase view without fading trees along the shoulder.
        const fade = tree ? smoothstep(range,.77*range,distance)*smoothstep(12,18,distance)
          : smoothstep(range,.63*range,distance);
        if (fade <= 0 || mesh.count === mesh.instanceMatrix.count) continue;
        dummy.position.copy(p.base).sub(eye);
        dummy.matrix.copy(p.transform).setPosition(dummy.position);
        if (tree) mesh.geometry.attributes.coverage.setX(mesh.count,fade);
        else dummy.matrix.scale(dummy.scale.setScalar(fade));
        mesh.setMatrixAt(mesh.count,dummy.matrix);
        mesh.setColorAt(mesh.count++,tint.setRGB(p.tone,p.tone*.93+.07,p.tone*.81+.19));
        if (!tree || shadow.count === shadow.instanceMatrix.count) continue;
        const h = p.size;
        across.crossVectors(sun,p.normal);
        if (across.lengthSq() < 1e-10) across.setFromMatrixColumn(p.transform,0).cross(p.normal);
        across.normalize();
        away.crossVectors(across,p.normal);
        dummy.position.addScaledVector(away,shadowOffset*h).addScaledVector(p.normal,.11);
        projection.makeBasis(across.multiplyScalar(shadowWidth*h),p.normal,away.multiplyScalar(shadowLength*h));
        shadow.geometry.attributes.coverage.setX(shadow.count,fade);
        shadow.setMatrixAt(shadow.count++,projection.setPosition(dummy.position));
      }
    };
  }
  const trees = stand(142,118,true), tufts = stand(14,381,false);
  function update(eye,sun) {
    for (const mesh of object.children) mesh.count = 0;
    if (Math.abs(eye.length()-world.radius) > world.relief+240) return;
    foot.copy(eye).normalize();
    const up = foot.toArray();
    const altitude = Math.abs(eye.length()-world.radius-world.height(up));
    if (altitude > 240) return;
    foot.multiplyScalar(world.radius);
    trees(eye,sun,altitude);
    tufts(eye,sun,altitude);
    object.position.copy(eye);
    for (const mesh of object.children) {
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
      const {coverage} = mesh.geometry.attributes;
      if (coverage && mesh.count) coverage.needsUpdate = true;
    }
  }
  function dispose() {
    for (const mesh of object.children) {
      mesh.geometry.dispose();
      mesh.dispose();
    }
    material.dispose();
    needles.map.dispose();
    needles.dispose();
    grass.material.dispose();
    shadow.material.dispose();
  }
  return {object,update,dispose};
}
