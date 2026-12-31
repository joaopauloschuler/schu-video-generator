// vidgen/planet-worlds · Each world binds one seed to its own terrain and sites.
import {MARS} from "./planet-surface.js";
import {MOON, MERCURY} from "./planet-airless.js";

export {MARS, MOON, MERCURY};
export const WORLDS = Object.freeze([MARS, MOON, MERCURY]);

/** The original Explorer URL and unknown ids open Mars. */
export function worldById(id) {
  return WORLDS.find(world => world.id === id) ?? MARS;
}
