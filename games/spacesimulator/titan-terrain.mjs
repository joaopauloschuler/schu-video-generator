import { titanHeight } from './titan-world.mjs';

export const SIDE = 80;
const STRIDE = SIDE + 1;

// Each finer square fills the hole in the previous one. Snap to four cells
// so a moving boundary always falls on whole cells of the coarser mesh.
function grid(step, sample) {
  const count = STRIDE * STRIDE;
  const position = new Float32Array(count * 3);
  const coarse = new Float32Array(count * 2);
  const slope = new Float32Array(count * 2);
  const indices = new Uint16Array(SIDE * SIDE * 6);
  let heights = new Float32Array(count), scratch = new Float32Array(count);
  let centerX, centerZ, holeX, holeZ, seed, land;

  function update(f, child) {
    const cx = 4 * Math.round(f.x / (4 * step));
    const cz = 4 * Math.round(-f.y / (4 * step));
    const dx = cx - centerX, dz = cz - centerZ;
    const shifted = cx !== centerX || cz !== centerZ || seed !== f.titanSeed;
    if (shifted) {
      land = false;
      for (let j = 0; j <= SIDE; j++) for (let i = 0; i <= SIDE; i++) {
        const k = j * STRIDE + i;
        const x = step * (i + cx - SIDE / 2), z = step * (j + cz - SIDE / 2);
        const cached = seed === f.titanSeed && i + dx >= 0 && i + dx <= SIDE && j + dz >= 0 && j + dz <= SIDE;
        const h = cached ? heights[k + dx + dz * STRIDE] : sample(x, -z, f.titanSeed);
        scratch[k] = h;
        if (scratch[k] >= 0) land = true;
        position[3*k] = x;
        position[3*k+1] = h;
        position[3*k+2] = z;
      }
      [heights, scratch] = [scratch, heights];
      // Midpoints on a coarse diagonal interpolate its two opposite ends.
      for (let j = 0; j <= SIDE; j++) for (let i = 0; i <= SIDE; i++) {
        const k = j * STRIDE + i;
        const offset = (j % 2) * STRIDE - (i % 2);
        coarse[k * 2] = .5 * (heights[k - offset] + heights[k + offset]);
        coarse[k * 2 + 1] = 1 / step;
        slope[2*k] = (heights[i ? k-1 : k] - heights[i < SIDE ? k+1 : k]) / (2*step);
        slope[2*k+1] = (heights[j ? k-STRIDE : k] - heights[j < SIDE ? k+STRIDE : k]) / (2*step);
      }
      centerX = cx;
      centerZ = cz;
      seed = f.titanSeed;
    }
    const cutX = child ? child.cx / 2 - cx + SIDE / 4 : -SIDE;
    const cutZ = child ? child.cz / 2 - cz + SIDE / 4 : -SIDE;
    const cut = holeX !== cutX || holeZ !== cutZ;
    if (cut) {
      let n = 0;
      for (let j = 0; j < SIDE; j++) for (let i = 0; i < SIDE; i++) {
        if (i >= cutX && i < cutX + SIDE / 2 && j >= cutZ && j < cutZ + SIDE / 2) continue;
        const k = j * STRIDE + i;
        indices[n++] = k;
        indices[n++] = k + STRIDE;
        indices[n++] = k + 1;
        indices[n++] = k + 1;
        indices[n++] = k + STRIDE;
        indices[n++] = k + STRIDE + 1;
      }
      holeX = cutX;
      holeZ = cutZ;
    }
    return { shifted, cut, cx, cz, land };
  }
  const cells = step === 2 ? SIDE**2 : SIDE**2 - (SIDE/2)**2;
  return { position, coarse, slope, indices, step, update, count: cells*6 };
}

/** Nested ground grids, from 2 m near the floats to a 20 km horizon. */
export function titanTerrain(sample = titanHeight, count = 9) {
  return Array.from({ length: count }, (_, i) => grid(2 << i, sample));
}
