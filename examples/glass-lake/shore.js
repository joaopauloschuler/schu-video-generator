import * as THREE from 'three';
import { rng, smoothstep } from 'vidgen/music-time';
import { softShadows } from 'vidgen/three-finish';
import { cabinArt } from 'vidgen/space-cabin';
import { createRacer, createRover, finishMarkers } from 'vidgen/space-rover';
import { noiseTile } from 'vidgen/space-clouds';
import { INLET, SPRINT_BOX, WATER, lakeTerrain } from 'vidgen/space-lake';

const {sin, cos, PI} = Math;
const sun = new THREE.Vector3(-.23, .211, -1).normalize();

function sunset(scene, field) {
  const uniforms = {field, sun: {value: sun}, time: {value: 0}, ice: {value: 0}};
  function surface(geometry, shade) {
    const mesh = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
      uniforms, side: THREE.DoubleSide,
      vertexShader: `
        varying vec3 point;
        void main(){
          point=(modelMatrix*vec4(position,1.)).xyz;
          gl_Position=projectionMatrix*viewMatrix*vec4(point,1.);
        }`,
      fragmentShader: `
        varying vec3 point;
        uniform vec3 sun;
        uniform float time, ice;
        uniform sampler2D field;
        void main(){
          vec3 ray=normalize(point-cameraPosition);
          ${shade}
          gl_FragColor=vec4(color,1.);
          #include <colorspace_fragment>
        }`,
    }));
    scene.add(mesh);
    return mesh;
  }
  const sky = surface(new THREE.SphereGeometry(1850, 48, 24), `
    float height=max(ray.y,0.);
    float angle=length(ray-sun);
    float dusk=smoothstep(.012,.45,height);
    vec2 uv=ray.xz*vec2(.23,.91)/(.24+height);
    float streaks=texture2D(field,uv).a+.22*texture2D(field,uv*3.7).g;
    vec3 color=mix(vec3(1.,.46,.21),vec3(.072,.058,.16),dusk);
    color+=vec3(.63,.24,.08)*dusk*smoothstep(.41,.93,streaks);
    color+=vec3(1.,.49,.12)*exp(-4.6*angle);
    color+=vec3(1.,.89,.62)*(1.-smoothstep(.072,.075,angle));
  `);
  const water = surface(new THREE.CircleGeometry(81, 80).rotateX(-PI/2), `
    vec2 uv=point.xz*vec2(.039,.084);
    vec4 ripple=texture2D(field,uv+time*.012);
    vec4 grain=texture2D(field,uv*3.7+ripple.rg*.09-time*.022);
    vec3 normal=normalize(vec3((ripple.r-.5)*.23,1.,(grain.a-.5)*.41));
    vec3 r=reflect(ray,normal);
    float glint=exp(-15.*distance(r.xz,sun.xz)-4.*abs(r.y-sun.y));
    vec3 color=mix(vec3(.006,.08,.16),vec3(.023,.49,.51),ripple.a);
    color=mix(color,vec3(.92,.45,.24),.58*pow(1.-abs(ray.y),4.5));
    color+=glint*(.54+grain.b*1.4)*vec3(1.7,.99,.41);
    vec4 frost=texture2D(field,point.xz*.027);
    color=mix(color,vec3(.37,.69,.79)*(.48+frost.r+smoothstep(.96,1.,1.-abs(frost.a-.55))),ice);
  `);
  water.position.set(INLET.x, WATER, INLET.z);
  return (p, camera) => {
    sky.position.copy(camera.position);
    uniforms.time.value = p.time;
    uniforms.ice.value = Number(p.frozen);
  };
}

function highlands(scene, field) {
  const site = {world: 'mars', site: 'borealis', west: -20, east: 20, north: -60, south: 20};
  const {n, positions, bed, height} = lakeTerrain(site, noiseTile().at, THREE.MathUtils);
  const ground = new THREE.PlaneGeometry(2, 2, n, n);
  ground.attributes.position.array.set(positions);
  ground.computeVertexNormals();
  const rock = new THREE.MeshLambertMaterial();
  const vehicle = new THREE.Vector4();
  rock.onBeforeCompile = shader => {
    shader.uniforms.field = field;
    shader.uniforms.vehicle = {value: vehicle};
    shader.vertexShader = 'varying vec3 point;\n' + shader.vertexShader.replace('#include <begin_vertex>',
      '#include <begin_vertex>\npoint=position;');
    shader.fragmentShader = 'varying vec3 point; uniform sampler2D field; uniform vec4 vehicle;\n' + shader.fragmentShader
      .replace('#include <map_fragment>', `
        vec2 uv=point.xz+point.y*vec2(.27,.14);
        vec4 mass=texture2D(field,uv*.005);
        vec4 sand=texture2D(field,uv*.047+mass.ag*.12);
        vec4 grit=texture2D(field,uv*.68+sand.br*.07);
        float band=sin(point.y*1.83+mass.g*7.+sand.a*.94);
        float stripe=.87+.13*band*smoothstep(3.,14.,point.y);
        vec3 dust=mix(vec3(.19,.057,.042),vec3(.73,.28,.091),mass.r*.62+sand.a*.43);
        float road=(1.-smoothstep(3.1,4.9,abs(point.x+20.)+sand.r))*smoothstep(-285.,-278.,point.z);
        float rut=1.-smoothstep(.12,.29,abs(abs(point.x+20.)-1.2)+.08*grit.a);
        dust*=1.+.31*road-.46*road*rut;
        vec2 delta=point.xz-vehicle.xy;
        vec2 axle=abs(vec2(dot(delta,vehicle.zw),dot(delta,vec2(-vehicle.w,vehicle.z))));
        float contact=exp(-.82*dot(axle*vec2(.93,.61),axle*vec2(.93,.61)));
        dust*=1.-.94*contact;
        diffuseColor.rgb=dust*stripe*(.43+.63*grit.g+.38*grit.b+.31*sand.b);
      `);
  };
  const mesh = new THREE.Mesh(ground, rock);
  mesh.receiveShadow = true;
  scene.add(mesh);
  const random = rng(730);
  const rocks = new THREE.InstancedMesh(new THREE.DodecahedronGeometry(),
    new THREE.MeshLambertMaterial({color: 0x8b4932, flatShading: true}), 1400);
  const stone = new THREE.Object3D();
  for (let i = 0; i < rocks.count; i++) {
    const x = -20 + (i % 2 ? -1 : 1) * (6.4 + random() ** 2 * 180);
    const z = -50 - random() * 390;
    const size = .09 + random() ** 3 * Math.min(5, Math.abs(x + 20) * .066);
    stone.position.set(x, bed(x, z), z);
    stone.scale.set(size, size * (.28 + .64 * random()), size * 1.1);
    stone.rotation.set(.17, i, .21);
    stone.updateMatrix();
    rocks.setMatrixAt(i, stone.matrix);
  }
  scene.add(rocks);
  return {height, vehicle};
}

function aim(camera, p, height, chase, elapsed, returning) {
  const {x, z, yaw, pitch, parked} = p;
  const y = height(x, z);
  if (parked) {
    // Start the hike looking back at the parked vehicle, then follow the recorded gaze.
    const look = chase ? 0 : 1 - smoothstep(.55, 2.5, elapsed);
    const turn = Math.atan2(x - parked.x, z - parked.z) - yaw;
    camera.position.set(x, y + 1.77, z);
    camera.fov = 71 + 17 * look;
    camera.rotation.set(pitch * (1 - look) - look * .025, yaw + look * Math.atan2(sin(turn), cos(turn)), 0, 'YXZ');
    return;
  }
  const arc = smoothstep(-.2, 3.48, elapsed);
  const crane = smoothstep(3.9, 5.8, elapsed) - smoothstep(5.8, 7.8, elapsed);
  const rover = p.mode === 'rover';
  let angle = yaw, distance = 7.5, lift = 3.15, aimY = 1.35;
  if (!chase) {
    angle += 2.23 - 2.1 * arc;
    distance = 6.25 + 1.42 * arc + 3.5 * crane;
    lift = 1.4 + arc * .95 + 4.6 * crane + 1.25 * smoothstep(5.2, 7.2, elapsed);
    aimY = .86 + .41 * arc + .82 * crane + .39 * arc * (1 - smoothstep(4, 5.2, elapsed));
    if (returning) {
      const drift = smoothstep(-.55, 2.2, elapsed);
      angle = yaw - .21 - .32 * drift;
      lift = 5.8 + 3.5 * drift;
      distance = 9 + 3 * drift;
      aimY = 2.2 + 1.7 * drift;
    }
  }
  if (rover) {
    lift += 1.18;
    aimY += .93;
    distance += 1.08;
  }
  const cx = x + distance * sin(angle), cz = z + distance * cos(angle);
  const ground = height(cx, cz);
  camera.position.set(cx, Math.max(ground + 1.04, y + lift), cz);
  camera.fov = 43;
  camera.lookAt(x, y + aimY, z);
}

export function shore(renderer, glow, field) {
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0xffb474, .0037);
  const sky = sunset(scene, field);
  const {height, vehicle} = highlands(scene, field);
  const light = new THREE.DirectionalLight(0xffd197, 5.6);
  softShadows(renderer, light, {mapSize: 1024, radius: 2, normalBias: .018});
  Object.assign(light.shadow.camera, {left: -18, right: 18, top: 18, bottom: -18, near: 1, far: 100});
  light.shadow.camera.updateProjectionMatrix();
  scene.add(light, light.target, new THREE.HemisphereLight(0xd9e7ff, 0xe68968, 1.67));
  const gate = finishMarkers(cabinArt(), height, SPRINT_BOX);
  const options = {height, glow, offworld: true};
  const models = {racer: createRacer(options), rover: createRover(options)};
  scene.add(gate, models.racer.object, models.rover.object);
  for (const root of [gate, models.racer.object, models.rover.object]) {
    root.traverse(o => {if (o.isMesh && !o.material.transparent) o.castShadow = true;});
  }
  return (p, camera, chase, elapsed, returning) => {
    const car = p.parked ?? p;
    for (const [id, model] of Object.entries(models)) model.object.visible = car.mode === id;
    gate.visible = p.mode === 'racer';
    models[car.mode].update(p.time, car);
    vehicle.set(car.x, car.z, cos(car.yaw), -sin(car.yaw));
    aim(camera, p, height, chase, elapsed, returning);
    light.target.position.set(p.x, p.y, p.z);
    light.position.copy(light.target.position).addScaledVector(sun, 53);
    sky(p, camera);
    return scene;
  };
}
