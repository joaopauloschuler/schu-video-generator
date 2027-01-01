// Small instanced stands of fir and broadleaf trees, and clumps of grass.
import * as THREE from "three";
import {rng, smoothstep} from "vidgen/music-time";
import {scatter, shadowDisks} from "./planet-scatter.js";

function plantGeometry(kind,seed,violet) {
  const random = rng(seed), vertices = [], colors = [];
  function vertex([x,y,z],rgb,k) {
    vertices.push(x,y,z);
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
    const w = .257-.033*level, h = .194+level*.126;
    const needles = [.044+.006*level,.121+.018*level,.069+.006*level];
    for (let j = 0; j < 9; j++) {
      const a = (j+level*.42)*Math.PI*2/9;
      const end = (angle,rise,r) => [w*r*Math.cos(angle),h+rise,w*r*Math.sin(angle)];
      const peak = [0,h+.26,0];
      const left = end(a-.43,.052,.68), right = end(a+.43,.052,.7);
      const sprig = end(a,-.09*random(),.84+.35*random());
      const tip = end(a,.104,.62), light = 1.1+random()*.65;
      for (const side of [left,right]) {
        vertex(side,needles,.47);
        vertex(tip,needles,light);
        vertex(sprig,needles,.73);
        vertex(tip,needles,light);
        vertex(peak,needles,1.16);
        vertex(side,needles,.47);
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
    crown(0,-.068,0,.032,.87,6,[.122,.065,.032],.72);
    if (kind === "fir") {
      for (let j = 0; j < 6; j++) boughs(j);
    } else {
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
  geometry.computeVertexNormals();
  return geometry;
}

// Trees write depth even during a fade. Offset the screen-door pattern by a
// fixed component of each tree's basis so overlapping crowns fill different pixels.
function treeFade(shader) {
  const varying = "varying vec2 vTreeFade;\n";
  shader.vertexShader = varying+"attribute float coverage;\n"+shader.vertexShader.replace(
    "#include <color_vertex>", "#include <color_vertex>\nvTreeFade = vec2(coverage,instanceMatrix[0].x);");
  shader.fragmentShader = varying+shader.fragmentShader.replace("#include <color_fragment>",`
    #include <color_fragment>
    #ifdef OPAQUE
      if (vTreeFade.x < 1.) {
        float grain = fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715)));
        if (fract(52.9829189*grain+vTreeFade.y) >= vTreeFade.x) discard;
      }
    #else
      diffuseColor.a *= vTreeFade.x;
    #endif
  `);
}

/** Camera-relative instances, distributed by the terrain's forest and grass weights. */
export function createVegetation(world) {
  const object = new THREE.Group();
  const material = new THREE.MeshLambertMaterial({vertexColors:true,side:THREE.DoubleSide});
  const violet = world.vegetation === "violet";
  const batch = (kind,skin = material,count = 1024) => new THREE.InstancedMesh(plantGeometry(kind,world.seed,violet),skin,count);
  const fir = batch("fir"), broadleaf = batch("broadleaf"), grass = batch("grass",material.clone(),2600);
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
          if (s.depth || p.probability >= (tree ? s.forest : s.grass)) {
            p.hidden = true;
            continue;
          }
          p.mesh = tree ? Math.abs(p.up.y) > .56 ? fir : broadleaf : grass;
          p.base = p.up.clone().multiplyScalar(world.radius+s.height);
          if (tree) p.normal = new THREE.Vector3(...world.ground(direction,2).normal);
          dummy.quaternion.setFromUnitVectors(vertical,p.up);
          dummy.rotateY(p.spin);
          dummy.scale.set(p.size*p.aspect,p.size,p.size*p.aspect);
          p.transform = new THREE.Matrix4().compose(p.base,dummy.quaternion,dummy.scale);
        }
        const mesh = p.mesh, distance = p.base.distanceTo(eye);
        // Clear the default 12 m chase view without fading trees along the shoulder.
        const fade = smoothstep(range,.63*range,distance)*(tree ? smoothstep(12,18,distance) : 1);
        if (fade <= 0 || mesh.count === mesh.instanceMatrix.count) continue;
        dummy.position.copy(p.base).sub(eye);
        dummy.matrix.copy(p.transform).setPosition(dummy.position);
        if (tree) mesh.geometry.attributes.coverage.setX(mesh.count,fade);
        else dummy.matrix.scale(dummy.scale.setScalar(fade));
        mesh.setMatrixAt(mesh.count,dummy.matrix);
        mesh.setColorAt(mesh.count++,tint.setRGB(p.tone,p.tone*.93+.07,p.tone*.81+.19));
        if (!tree || shadow.count === shadow.instanceMatrix.count) continue;
        const h = p.size;
        across.crossVectors(sun,p.normal).normalize();
        away.crossVectors(across,p.normal);
        dummy.position.addScaledVector(away,.24*h).addScaledVector(p.normal,.11);
        projection.makeBasis(across.multiplyScalar(.29*h),p.normal,away.multiplyScalar(.61*h));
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
    grass.material.dispose();
    shadow.material.dispose();
  }
  return {object,update,dispose};
}
