// A local patch, in metres east, up and south. Rebuild outside the visible range.
import * as THREE from "three";
import {rockGeometry} from "vidgen/space-phenomena";
import {lighting, shaft} from "vidgen/space-water";
import {noise} from "./planet-noise.js";
import {scatter} from "./planet-scatter.js";
import {tangentFrame} from "./planet-surface.js";

function optics(uniforms, kind) {
  return new THREE.ShaderMaterial({
    side:THREE.DoubleSide, uniforms:{...uniforms, kind:{value:kind}},
    vertexShader:`
      #include <common>
      #include <logdepthbuf_pars_vertex>
      varying vec3 p;
      void main() {
        vec4 point = vec4(position,1.);
        #ifdef USE_INSTANCING
          point = instanceMatrix*point;
        #endif
        p = (modelMatrix*point).xyz;
        gl_Position = projectionMatrix*modelViewMatrix*point;
        #include <logdepthbuf_vertex>
      }`,
    fragmentShader:lighting+shaft+`
      #include <logdepthbuf_pars_fragment>
      varying vec3 p;
      uniform sampler2D field;
      uniform float t, kind, daylight;
      uniform vec3 hue, origin;
      uniform mat3 basis;
      uniform vec2 entrance;
      uniform bool ice;
      void main() {
        #include <logdepthbuf_fragment>
        vec3 v = p-cameraPosition;
        float dist = length(v);
        vec3 ray = v/dist;
        vec3 coord = origin+basis*vec3(p.x,0.,p.z);
        vec2 uv = vec2(coord.x-coord.y*.48,coord.z+coord.y*.76)/32.;
        float h = clamp(.38+ray.y*.86,0.,1.);
        float u = ray.x+.13*ray.z+.58*ray.y+.025*cameraPosition.x;
        float rays = texture2D(field,vec2(u-.01*t,ray.y*.042+.013*t)).a;
        float light = (.25+.75*daylight)*h*h;
        vec3 haze = vec3(.001,.006,.023)+hue*(.015+light*(.27+.46*smoothstep(.3,.8,rays)));
        vec3 color = haze;
        if (kind > .5) {
          vec4 stone = texture2D(field,uv);
          vec4 grain = texture2D(field,uv*14.);
          float veins = smoothstep(.78,.98,1.-abs(stone.a+grain.g*.13-.56)*5.);
          vec3 normal = normalize(cross(dFdx(p),dFdy(p)));
          float bump = dot(normal,normalize(vec3(-.42,.8,-.5)));
          vec4 ripple = texture2D(field,uv*2.+stone.rg*.18+vec2(.018,-.025)*t);
          float band = 1.-smoothstep(.0,.1,abs(ripple.a-.5));
          if (kind == 2.) {
            float beam = exp(-.23*dot(p.xz-entrance,p.xz-entrance));
            float glaze = ice ? veins*.33-bump*.18 : ripple.g*.43+band*.29;
            color = hue*(.18+glaze+stone.g*.45+grain.a*.16)*(.47+.78*daylight);
            if (ice) color += vec3(.4,.94,1.)*beam;
          } else {
            float sand = .55+.18*sin(5.*coord.z+8.*stone.a+3.*ripple.g)+grain.a*.65;
            vec3 rock = mix(vec3(.15,.068,.038),vec3(.28,.43,.43),stone.g);
            color = rock*(.16+.16*daylight+.1*veins)*(.46+.6*bump)*sand;
            if (kind == 3.) color *= .44;
            color += hue*daylight*band*.18;
          }
        }
        float scatter = 0.;
        for (int i=0;i<2;i++) {
          color += vec3(.45,.78,.92)*spot(p-lamps[i],axes[i]);
          scatter += shaft(ray,dist,lamps[i],axes[i]);
        }
        color = mix(haze,color,exp(-.056*dist)*(1.-smoothstep(29.,44.,dist)));
        color += vec3(.076,.31,.46)*scatter;
        gl_FragColor = vec4(color,1.);
        #include <colorspace_fragment>
      }`,
  });
}

/** Sample the globe at the ROV. Keep a tangent basis through turns and over a pole. */
export function createSeabed(world, scene, uniforms) {
  const {radius,seed} = world, ice = Boolean(world.oceanDepth);
  const anchor = new THREE.Vector3(), east = new THREE.Vector3(), south = new THREE.Vector3();
  const basis = new THREE.Matrix3(), origin = new THREE.Vector3();
  Object.assign(uniforms,{basis:{value:basis}, origin:{value:origin}, ice:{value:ice},
    hue:{value:new THREE.Color(world.liquidName === "Methane" ? 0xf0a043 : ice ? 0x38b7f6 : 0x27e5df)}});
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(136,136,76,76).rotateX(-Math.PI/2),optics(uniforms,1));
  const roof = new THREE.Mesh(floor.geometry.clone(),optics(uniforms,2));
  const dome = new THREE.Mesh(new THREE.SphereGeometry(180,18,12),optics(uniforms,0));
  const rocks = new THREE.InstancedMesh(rockGeometry(seed,1,{craters:0}),optics(uniforms,3),1100);
  scene.add(dome,floor,roof,rocks);
  floor.frustumCulled = roof.frustumCulled = rocks.frustumCulled = false;
  let surface, scale;
  const local = (up, depth = 0) => new THREE.Vector3(east.dot(up)*scale,-depth,south.dot(up)*scale);
  const column = up => ice ? world.oceanDepth(up) : surface-world.floor(up);

  function relief(x,y,z) {
    return .24*noise(x,y,z,4,seed)+.31*noise(x,y,z,9,seed+1);
  }

  function rebuild(up,depth) {
    const frame = tangentFrame(up);
    anchor.fromArray(up);
    east.fromArray(frame.east);
    south.fromArray(frame.south);
    basis.setFromMatrix4(new THREE.Matrix4().makeBasis(east,anchor,south));
    origin.set(...up.map(v => (v*radius)%1600));
    surface = ice ? -world.iceThickness : world.height(up);
    scale = radius + surface - depth;
    const p = floor.geometry.attributes.position, q = roof.geometry.attributes.position;
    const dir = new THREE.Vector3();
    for (let i=0; i<p.count; i++) {
      dir.copy(anchor).addScaledVector(east,p.getX(i)/scale).addScaledVector(south,p.getZ(i)/scale).normalize();
      const bed = column(dir.toArray());
      const [x,y,z] = dir.multiplyScalar(radius).toArray();
      p.setY(i,-bed+relief(x,y,z));
      q.setY(i,ice ? .38*noise(x,y,z,4,seed)+.39*noise(x,y,z,6,seed+2) : 0);
    }
    p.needsUpdate = q.needsUpdate = true;
    const cell = up.map(v => Math.floor(v*radius/18));
    const obj = new THREE.Object3D();
    rocks.count = 0;
    scatter(seed,radius,cell,18,62,(at,random) => {
      if (rocks.count >= rocks.instanceMatrix.count) return;
      const offset = Math.min(.08,relief(at.x,at.y,at.z));
      const point = at.normalize(), bed = column(point.toArray());
      const size = .1+1.29*random()**3;
      obj.position.copy(local(point,bed+.09-offset));
      obj.scale.set(size,.12+size*.44,size*(.51+random()));
      obj.rotation.y = random()*Math.PI;
      obj.updateMatrix();
      rocks.setMatrixAt(rocks.count++,obj.matrix);
    });
    rocks.instanceMatrix.needsUpdate = true;
  }

  function update({up,depth,forward}, bore) {
    const dir = new THREE.Vector3(...up);
    const bottom = ice ? world.oceanDepth(up) : world.depth(up);
    const visible = depth < 65 || bottom-depth < 65;
    if (dir.distanceTo(anchor)*radius > 12 || visible && Math.abs(scale-(radius+surface-depth)) > 85) rebuild(up,depth);
    const center = local(dir,depth), nose = new THREE.Vector3(...forward);
    const yaw = Math.atan2(-east.dot(nose),-south.dot(nose));
    // The tangent projection folds the far hemisphere onto this patch.
    const entry = new THREE.Vector3(...bore);
    const hole = anchor.dot(entry) > 0 ? local(entry) : new THREE.Vector3(scale,0,0);
    uniforms.entrance.value.set(hole.x,hole.z);
    dome.position.copy(center);
    floor.visible = rocks.visible = bottom-depth < 65;
    roof.visible = depth < 65;
    return {center,hole,yaw};
  }
  function dispose() {
    for (const mesh of [floor,roof,dome,rocks]) {
      mesh.geometry.dispose();
      mesh.material.dispose();
    }
    rocks.dispose();
  }
  return {update, dispose};
}
