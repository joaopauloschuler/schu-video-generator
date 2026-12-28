import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';

// The local orbit frame shares the visible Earth's angular radius and sunlight.
export const EARTH_DIRECTION = new Vector3(-.46,-.864,-.19).normalize();
export const EARTH_RADIUS_RATIO = .8;
export const SUN_DIRECTION = new Vector3(-.68,.84,-.56).normalize();

export function sunlight(settings={}) {
  if (!settings || typeof settings!=='object' || Array.isArray(settings)) throw new Error('Invalid solar thermal settings.');
  const { mode='tracking', distanceAU=1, eclipse=false } = settings;
  if (!['tracking','fixed','stowed'].includes(mode) || typeof eclipse!=='boolean' ||
      !Number.isFinite(distanceAU) || distanceAU<.1 || distanceAU>100) {
    throw new Error('Invalid solar thermal settings.');
  }
  return { mode, distanceAU, eclipse };
}

/** Heat available before the device intake limit. Fixed collectors expose only their upper face. */
export function solarHeat(bodies,state) {
  const { mode, distanceAU, eclipse } = sunlight(state.sun);
  const sun = SUN_DIRECTION.clone().applyQuaternion(new Quaternion(...(state.quaternion ?? [])).invert());
  let areaM2 = 0, projectedM2 = 0, trackingM2 = 0;
  for (const { b,h } of bodies) {
    const panel = (b.solarM2 ?? 0) * h;
    const skin = (b.solarSkinM2 ?? 0) * h;
    const incidence = Math.max(0,b.up.dot(sun));
    trackingM2 += panel;
    areaM2 += panel + skin;
    projectedM2 += skin * incidence + panel * (mode==='tracking' ? 1 : mode==='fixed' ? incidence : 0);
  }
  const irradianceWm2 = eclipse ? 0 : 1361 / distanceAU**2;
  const heatKW = projectedM2 * irradianceWm2 * .95 / 1000;
  return { areaM2, trackingM2, projectedM2, irradianceWm2, heatKW };
}
