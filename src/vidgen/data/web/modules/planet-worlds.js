// vidgen/planet-worlds · Each world binds one seed to its own terrain and sites.
import {MARS} from "./planet-surface.js";
import {MOON, MERCURY} from "./planet-airless.js";
import {VENUS, IO} from "./planet-volcanic.js";
import {EARTH} from "./planet-earth.js";

export {MARS, MOON, MERCURY, VENUS, IO, EARTH};
export const WORLDS = Object.freeze([MARS, MOON, MERCURY, VENUS, IO, EARTH]);

/** The original Explorer URL and unknown ids open Mars. */
export function worldById(id) {
  return WORLDS.find(world => world.id === id) ?? MARS;
}
