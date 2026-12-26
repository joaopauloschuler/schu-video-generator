import * as THREE from 'three';

const TAU = 2 * Math.PI;

// Eight slightly billowed gores. Duplicate the edges so the normals break at
// the tensioned seams, and let the pleats catch the light as the sail opens.
function membrane() {
  const positions = [], uv = [], indices = [], rig = [];
  const rows = 14, cols = 36;
  for (let sector = 0; sector < 8; sector++) {
    const angle = sector * TAU / 8, c = Math.cos(angle), s = Math.sin(angle);
    for (let j = 0; j <= rows; j++) for (let i = 0; i <= cols; i++) {
      const u = i / cols, v = j / rows, r = 2.2 + v * 23;
      const a = (2 * u - 1) * r * Math.tan(TAU / 16);
      const x = r * c - a * s, z = r * s + a * c;
      const y = -3.2 * v + (1.6 * Math.sin(Math.PI * u) + .13 * Math.sin(6 * TAU * u)) * Math.sin(Math.PI * v);
      if (i === 0 && j === rows) rig.push(0, 3, 0, x, y, z);
      const k = positions.length / 3;
      if (i && j) indices.push(k - cols - 2, k - 1, k, k - cols - 2, k, k - cols - 1);
      positions.push(x, y, z);
      uv.push(u, v);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setIndex(indices);
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  geometry.computeVertexNormals();
  const cloth = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
    side: THREE.DoubleSide, uniforms: { time: { value: 0 } },
    vertexShader: `
      varying vec2 panel;
      varying vec3 reflection;
      void main() {
        panel = uv;
        vec4 eye = modelViewMatrix * vec4(position, 1.);
        reflection = reflect(normalize(eye.xyz), normalize(normalMatrix * normal));
        gl_Position = projectionMatrix * eye;
      }`,
    fragmentShader: `
      varying vec2 panel;
      varying vec3 reflection;
      uniform float time;
      void main() {
        float u = panel.x, r = panel.y;
        float ripple = sin(90.*r + sin(18.*u))*.09 + sin(88.*u+13.*r)*.08;
        float phase = 4.*reflection.x + 5.*reflection.y + 3.*r + ripple + .38*sin(time*.8);
        vec3 silver = vec3(.62,.78,.92) + .25*cos(phase + vec3(0.,2.,4.));
        float glint = pow(max(0.,cos(phase*1.9)),10.);
        vec3 color = silver * (.68 + .24*cos(phase*2.) + ripple) + glint*.65;
        vec2 seam = abs(fract(panel*vec2(6.,14.))-.5);
        color *= 1. - .22*smoothstep(.46,.5,max(seam.x,seam.y));
        if (u < .009 || u > .991 || r > .987) color = vec3(.06,.11,.22);
        if (r > .965 && r < .985) color = vec3(1.,.69,.26);
        gl_FragColor = vec4(color,1.);
        #include <colorspace_fragment>
      }`,
  }));
  const lines = new THREE.BufferGeometry();
  lines.setAttribute('position', new THREE.Float32BufferAttribute(rig, 3));
  cloth.add(new THREE.LineSegments(lines, new THREE.LineBasicMaterial({ color: 0xffd678 })));
  return cloth;
}

function laser() {
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(4.5, 2, 120, 28, 1, true),
    new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { time: { value: 0 } },
      vertexShader: `
        varying float axis, facing;
        void main() {
          vec4 eye = modelViewMatrix * vec4(position, 1.);
          vec3 side = normalize(cross(eye.xyz, normalMatrix * vec3(0.,1.,0.)));
          float edge = dot(normalize(normalMatrix * normal), side);
          facing = 1. - edge * edge;
          axis = position.y;
          gl_Position = projectionMatrix * eye;
        }`,
      fragmentShader: `
        uniform float time;
        varying float axis, facing;
        void main() {
          float r = max(facing,0.);
          float pulse = .65 + .35*cos(.5*axis - 14.*time);
          vec3 light = vec3(.03,.26,.88)*(.35+pulse)*r*r + vec3(.85,1.,1.)*pow(r,38.);
          gl_FragColor = vec4(light * smoothstep(-60.,-40.,axis),1.);
        }`,
    }));
  beam.add(new THREE.PointLight(0x63eaff, 150, 30).translateY(56));
  return beam;
}

export function lightSail() {
  const object = new THREE.Group(), cloth = membrane(), beam = laser();
  object.add(cloth, beam);
  object.position.y = -15;
  return { object, update(f, p) {
    beam.visible = f.stage === 'proximaBeam';
    const spread = beam.visible ? 1 : THREE.MathUtils.smoothstep(p.progress, 0, 1);
    cloth.scale.set(.09 + .91 * spread, 1, .09 + .91 * spread);
    cloth.material.uniforms.time.value = f.elapsed;
    if (!beam.visible) return;
    beam.position.set((p.targetX - f.trimX) * 4.5, -60, 0);
    beam.material.uniforms.time.value = f.elapsed;
  } };
}
