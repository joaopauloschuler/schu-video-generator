// vidgen/planet-worlds · Each world binds one seed to its own terrain and sites.
import {GIANT_SITES} from "./planet-giant-sites.js";
import {exoplanet} from "./planet-exoplanets.js";
import {MARS} from "./planet-surface.js";
import {MOON, MERCURY} from "./planet-airless.js";
import {VENUS, IO} from "./planet-volcanic.js";
import {EARTH} from "./planet-earth.js";
import {EUROPA, GANYMEDE, CALLISTO, TITAN, ENCELADUS, TRITON, PLUTO} from "./planet-ice.js";

export {MARS, MOON, MERCURY, VENUS, IO, EARTH, EUROPA, GANYMEDE, CALLISTO, TITAN, ENCELADUS, TRITON, PLUTO};
export const WORLDS = Object.freeze([
  MARS, MOON, MERCURY, VENUS, IO, EARTH, EUROPA, GANYMEDE, CALLISTO, TITAN, ENCELADUS, TRITON, PLUTO,
]);

export const destinations = Object.freeze([...WORLDS,...GIANT_SITES]);

function solid(id) {
  return WORLDS.find(world => world.id === id) ?? exoplanet(id);
}

/** Resolve an exact flight destination. Only the Explorer picker may fall back to Mars. */
export function destination(id) {
  return solid(id) ?? GIANT_SITES.find(world => world.id === id);
}

/** The original Explorer URL and unknown ids open Mars. */
export function worldById(id) {
  return solid(id) ?? MARS;
}
