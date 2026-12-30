import * as THREE from 'three';
import { CATALOG } from './yard-blueprint.mjs';
import { antigravityHint, button, el, node, number, torque } from './yard-ui.mjs';

// Draw the kit once in a single atlas, without changing the hangar canvas.
function thumbnails({ ship, renderer }, types) {
  const columns = 7, rows = Math.ceil(types.length/columns);
  const width = 150, height = 112, size = width * columns;
  const atlas = new THREE.WebGLRenderTarget(size,height*rows,{ colorSpace:THREE.SRGBColorSpace });
  const camera = new THREE.OrthographicCamera(0,size,rows*height,0,1,900);
  camera.position.z = 450;
  const scene = new THREE.Scene();
  const key = new THREE.DirectionalLight(0xfff9ee,3);
  const rim = new THREE.DirectionalLight(0x8edfff,3);
  key.position.set(-3,6,5);
  rim.position.set(3,1,-4);
  scene.add(key,rim,new THREE.HemisphereLight(0xc9e0ff,0x8098bd,1.25));
  types.forEach((type,i) => {
    const group = ship.preview(type);
    const exhaust = [];
    group.traverse(mesh => { if (mesh.userData.plume) exhaust.push(mesh); });
    for (const mesh of exhaust) mesh.removeFromParent();
    if (CATALOG[type].pressure) group.rotation.set(1,.32,0);
    else group.rotation.set(.42,CATALOG[type].thrustN ? -.85 : 2.2,0);
    const box = new THREE.Box3().setFromObject(group,true);
    const dimensions = box.getSize(new THREE.Vector3());
    const scale = .88*Math.min(width/dimensions.x,height/dimensions.y);
    group.scale.setScalar(scale);
    group.position.set((i%columns+.5)*width,(Math.floor(i/columns)+.5)*height,0)
      .addScaledVector(box.getCenter(new THREE.Vector3()),-scale);
    scene.add(group);
  });
  const previous = renderer.getRenderTarget();
  const alpha = renderer.getClearAlpha();
  const pixels = new Uint8Array(size*height*rows*4);
  try {
    renderer.setClearAlpha(0);
    renderer.setRenderTarget(atlas);
    renderer.render(scene,camera);
    renderer.readRenderTargetPixels(atlas,0,0,size,height*rows,pixels);
  } finally {
    renderer.setRenderTarget(previous);
    renderer.setClearAlpha(alpha);
    atlas.dispose();
  }
  return types.map((_,i) => {
    const tile = document.createElement('canvas');
    tile.width = width;
    tile.height = height;
    tile.setAttribute('aria-hidden','true');
    const context = tile.getContext('2d');
    const image = context.createImageData(width,height);
    for (let row = 0; row < height; row++) {
      const from = ((Math.floor(i/columns)*height + height-row-1)*size + (i%columns)*width)*4;
      image.data.set(pixels.subarray(from,from+width*4),row*width*4);
    }
    context.putImageData(image,0,0);
    return tile;
  });
}

export function populateCatalog(h, choose) {
  const types = Object.keys(CATALOG);
  const search = el('search'), filter = el('group'), catalog = el('catalog');
  const groups = new Set(types.map(type => CATALOG[type].group));
  for (const group of groups) filter.add(new Option(group,group));
  const tiles = types.map(type => {
    const { name, massKg, price, fuel, gyroNm, intakeKW } = CATALOG[type];
    const item = button(name, () => choose(type));
    item.title = [name, number(massKg)+' kg dry', number(price)+' cr', fuel,
      gyroNm && '+'+torque(gyroNm)+' steering', intakeKW && antigravityHint].filter(Boolean).join(' · ');
    item.dataset.type = type;
    return item;
  });
  function refresh() {
    const query = search.value.trim().toLowerCase();
    const items = [];
    for (const group of groups) {
      if (filter.value && filter.value !== group) continue;
      const found = tiles.filter(({dataset:{type}}) => {
        const spec = CATALOG[type];
        return spec.group === group && [spec.name,type,group,spec.fuel,spec.keywords].join(' ').toLowerCase().includes(query);
      });
      if (found.length) items.push(node('h3',group),...found);
    }
    catalog.replaceChildren(...(items.length ? items : [node('p','No matching parts.')]));
    catalog.scrollTop = 0;
  }
  search.oninput = filter.onchange = refresh;
  refresh();
  const art = thumbnails(h, types);
  tiles.forEach((tile,i) => tile.prepend(art[i]));
}
