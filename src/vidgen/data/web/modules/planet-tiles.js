// Cube-sphere terrain. Each mesh has its own origin in body-fixed metres.
// Three multiplies view × model in double precision before sending it to the GPU.
import * as THREE from "three";
import {faceDirection} from "vidgen/planet-surface";

const CELLS = 16, ROW = CELLS + 1, GRID = ROW * ROW;
const MAX_PLAN = 640, MAX_CACHE = 896;

function topology() {
  const indices = [], rim = [];
  for (let y = 0; y < CELLS; y++) for (let x = 0; x < CELLS; x++) {
    const i = y*ROW + x;
    indices.push(i, i+ROW, i+1, i+1, i+ROW, i+ROW+1);
  }
  for (let i = 0; i < CELLS; i++) rim.push(i*ROW);
  for (let i = 0; i < CELLS; i++) rim.push(GRID-ROW+i);
  for (let i = 0; i < CELLS; i++) rim.push(GRID-1-i*ROW);
  for (let i = 0; i < CELLS; i++) rim.push(CELLS-i);
  for (let i = 0; i < rim.length; i++) {
    const j = (i+1) % rim.length;
    indices.push(rim[i], GRID+i, rim[j], rim[j], GRID+i, GRID+j);
  }
  return {rim, indices: new Uint16Array(indices)};
}
const {rim, indices} = topology();

const vector = () => new THREE.Vector3();
const projectionScale = d => Math.max(Math.abs(d[0]), Math.abs(d[1]), Math.abs(d[2]));
const attribute = n => new THREE.BufferAttribute(new Float32Array((GRID + rim.length)*n), n);
const coverMask = () => new THREE.BufferAttribute(new Uint8Array((GRID + rim.length)*4), 4, true);

function tileSurface(options,width) {
  return width > 5000 && options.coarseSurface || options.surface;
}

function tileMesh(tile, parent, options) {
  const {radius, material, volcanic, liquid, motorway} = options;
  const surface = tileSurface(options,tile.width);
  const geometry = new THREE.BufferGeometry();
  const position = attribute(3), normal = attribute(3), albedo = attribute(4);
  const collapse = attribute(4), lowNormal = attribute(3), lowAlbedo = attribute(4);
  const cover = coverMask(), lowCover = coverMask();
  const heat = volcanic ? attribute(2) : null;
  let wet = 0;
  const water = liquid ? attribute(2) : null;
  const corridor = motorway ? attribute(3) : null;
  const {face, u, v, span, center} = tile;
  const step = span/CELLS, stride = ROW+2, border = new Float32Array(stride*stride*3);
  const up = [0, 0, 0], sample = {}, p = vector(), east = vector(), down = vector();
  for (let y = -1; y <= ROW; y++) for (let x = -1; x <= ROW; x++) {
    faceDirection(face, u + x*step, v + y*step, up);
    surface(up, sample);
    p.fromArray(up).multiplyScalar(radius + sample.height).sub(center);
    p.toArray(border, ((y+1)*stride + (x+1))*3);
    if (x >= 0 && x < ROW && y >= 0 && y < ROW) {
      const i = y*ROW+x;
      position.setXYZ(i, p.x, p.y, p.z);
      albedo.setXYZW(i, sample.r, sample.g, sample.b, sample.rock);
      cover.setXYZW(i, sample.ice ?? 0, sample.sand ?? 0, sample.grass ?? 0,
        sample.graded || sample.depth ? 0 : 1);
      if (water) {
        water.setX(i, Number(sample.depth > 0));
        if (sample.depth > 0) wet++;
      }
      if (corridor) corridor.setXYZ(i,sample.roadOffset,sample.aboveDeck,sample.onRoute);
      if (heat) heat.setX(i, sample.heat ?? 0);
    }
  }

  const coarse = parent?.geometry.attributes;
  const offset = (tile.x%2 + tile.y%2*ROW) * CELLS/2;
  for (let y = 0; y < ROW; y++) for (let x = 0; x < ROW; x++) {
    const i = y*ROW+x, h = (y+1)*stride + (x+1);
    east.fromArray(border, (h+1)*3).sub(p.fromArray(border, (h-1)*3));
    down.fromArray(border, (h+stride)*3).sub(p.fromArray(border, (h-stride)*3));
    down.cross(east).normalize();
    normal.setXYZ(i, down.x, down.y, down.z);
    if (!parent) continue;
    // The parent's diagonal runs from lower left to upper right. Odd vertices
    // meet its edge midpoints, even ones already coincide with parent vertices.
    const a = offset + (x>>1) + ((y+1)>>1)*ROW;
    const b = offset + ((x+1)>>1) + (y>>1)*ROW;
    if (water) water.setY(i, (coarse.water.getX(a)+coarse.water.getX(b))*.5);
    if (heat) heat.setY(i, (coarse.heat.getX(a)+coarse.heat.getX(b))*.5);
    p.fromBufferAttribute(coarse.position, a).lerp(east.fromBufferAttribute(coarse.position, b), .5);
    p.add(parent.position).sub(center).sub(east.fromBufferAttribute(position, i));
    const scale = projectionScale(faceDirection(face, u+x*step, v+y*step, up));
    collapse.setXYZW(i, p.x, p.y, p.z, 1/(span*radius*scale**1.5));
    for (let j = 0; j < 3; j++) lowNormal.array[i*3+j] =
      (coarse.normal.array[a*3+j]+coarse.normal.array[b*3+j])*.5;
    for (let j = 0; j < 4; j++) {
      lowAlbedo.array[i*4+j] = (coarse.albedo.array[a*4+j]+coarse.albedo.array[b*4+j])*.5;
      lowCover.array[i*4+j] = Math.round((coarse.cover.array[a*4+j]+coarse.cover.array[b*4+j])*.5);
    }
  }
  const attributes = {position, normal, albedo, collapse, lowNormal, lowAlbedo, cover, lowCover};
  if (heat) attributes.heat = heat;
  if (water) attributes.water = water;
  if (corridor) attributes.corridor = corridor;
  rim.forEach((i, j) => {
    const dst = GRID + j;
    for (const attr of Object.values(attributes)) attr.copyAt(dst, attr, i);
    p.fromBufferAttribute(position, i);
    p.addScaledVector(east.copy(p).add(center).normalize(), -tile.width/CELLS*.65);
    if (corridor) corridor.setY(dst,corridor.getY(i)-tile.width/CELLS*.65);
    position.setXYZ(dst, p.x, p.y, p.z);
  });
  for (const [name, attr] of Object.entries(attributes)) geometry.setAttribute(name, attr);
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.copy(center);
  mesh.frustumCulled = false;
  if (water) {
    mesh.userData.wet = wet > 0;
    mesh.userData.submerged = wet === GRID;
    mesh.userData.tileWidth = tile.width;
  }
  mesh.name = tile.key;
  return mesh;
}

function plan(camera, eye, options) {
  const {radius, relief} = options;
  const frustum = new THREE.Frustum().setFromProjectionMatrix(
    new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
  const r = eye.length(), altitude = Math.max(0, r-radius);
  // Keep the finest grid near 20 cm on bodies of different sizes.
  const maxLevel = Math.ceil(Math.log2(2*radius/(CELLS*.21)));
  const split = 2.75 + Math.min(24, 10*altitude/radius);
  // Sightline grazing an inner sphere, with relief allowed at both ends.
  const inner = radius-relief, outer = radius+relief;
  const horizon = Math.acos(Math.min(1, inner/r)) + Math.acos(inner/outer);
  const up = eye.clone().normalize(), bounds = new THREE.Sphere();
  const nodes = [], queue = [], sample = {};
  function visit(face, level, x, y, parent) {
    const span = 2 / 2**level, u = x*span - 1, v = y*span - 1;
    const dir = faceDirection(face, u+span/2, v+span/2);
    const scale = projectionScale(dir), width = span*radius*scale**1.5;
    const center = vector().fromArray(dir);
    const visible = center.dot(up) > Math.cos(Math.min(Math.PI, horizon + span*.71));
    if (!visible && parent) return;
    tileSurface(options,width)(dir, sample);
    center.multiplyScalar(radius + sample.height);
    bounds.center.copy(center);
    bounds.radius = span*radius*.71*Math.min(1, scale+span*.71) + Math.min(2*relief, width*.58);
    const inView = visible && frustum.intersectsSphere(bounds);
    if (!inView && parent) return;
    const score = eye.distanceTo(center)/width;
    const node = {face, level, x, y, u, v, span, center, width, score, parent,
      key: [face, level, x, y].join("/"), inView, children: []};
    nodes.push(node);
    if (parent) parent.children.push(node);
    if (inView && level < maxLevel && score < split) queue.push(node);
  }
  for (let face = 0; face < 6; face++) visit(face, 0, 0, 0, null);
  // Refine nearest in projected size first, even if a very wide lens hits the cap.
  while (queue.length && nodes.length <= MAX_PLAN-4) {
    let best = 0;
    for (let i = 1; i < queue.length; i++) if (queue[i].score < queue[best].score) best = i;
    const [parent] = queue.splice(best, 1);
    for (let i = 0; i < 4; i++) {
      visit(parent.face, parent.level+1, parent.x*2 + i%2, parent.y*2 + (i>>1), parent);
    }
    if (!parent.children.length) parent.inView = false;
  }
  const cutoff = queue.reduce((limit, node) => Math.min(limit, node.score), split);
  // A split uses the tile centre. Allow roughly half a diagonal to its rim so
  // the parent is unmorphed and its half-width children fully collapse there.
  const margin = Math.min(.75, .29*cutoff);
  return {nodes, range: new THREE.Vector2(cutoff+margin, 2*(cutoff-margin))};
}

/** A bounded tile cache for a radial surface(up, out), with heights within ±relief metres. */
export function createTerrain(options) {
  const object = new THREE.Group(), cache = new Map();
  const eye = vector();
  function update(camera, {budget = 8, settle = false} = {}) {
    if (!Number.isInteger(budget) || budget < 0) throw new RangeError("Tile budget must be a non-negative integer");
    camera.updateMatrixWorld();
    eye.setFromMatrixPosition(camera.matrixWorld);
    const {nodes, range} = plan(camera, eye, options);
    options.material.uniforms.uRange.value = range;
    let built = 0, pending = 0, level = 0;
    object.clear();
    for (const node of nodes) {
      let mesh = cache.get(node.key);
      if (mesh) cache.delete(node.key);
      else if (settle || !node.parent || built < budget) {
        mesh = tileMesh(node, node.parent?.mesh, options);
        built++;
      } else {
        pending++;
        continue;
      }
      cache.set(node.key, mesh);
      node.mesh = mesh;
    }
    function show(node) {
      if (!node.inView) return;
      if (node.children.length && node.children.every(child => child.mesh)) {
        node.children.forEach(show);
      } else {
        object.add(node.mesh);
        level = Math.max(level, node.level);
      }
    }
    for (let i = 0; i < 6; i++) show(nodes[i]);
    while (cache.size > MAX_CACHE) {
      const key = cache.keys().next().value;
      cache.get(key).geometry.dispose();
      cache.delete(key);
    }
    return {visible: object.children.length, cached: cache.size, level, built, pending};
  }

  function dispose() {
    object.clear();
    for (const mesh of cache.values()) mesh.geometry.dispose();
    cache.clear();
  }
  return {object, update, dispose};
}
