// Body-fixed equinox model. The prime meridian faces the Sun at epoch.
import {latLon, onGlobe} from "./planet-surface.js";
import {clamp, mix, noise, seedKey} from "./planet-noise.js";

const wrap = x => x - Math.floor(x);
const direction = climate => climate.rotationSeconds < 0 ? -1 : 1;
const day = climate => climate.solarDaySeconds ?? 86400;

/** Simulated seconds from the epoch for a given local hour on a 24-part solar day. */
export function solarSecondsAt({climate}, up, hour) {
  return day(climate) * ((hour - 12)/24 - direction(climate)*latLon(up)[1]/360);
}

/** Unit direction to the Sun and rotation of the stars about +Y in radians. */
export function solarState({climate}, seconds = 0) {
  const longitude = -direction(climate)*360*wrap(seconds/day(climate));
  const rotation = climate.rotationSeconds ?? day(climate);
  return {sun: onGlobe(0, longitude), starAngle: -2*Math.PI*wrap(seconds/rotation)};
}

/** Local solar hour, surface temperature, pressure, wind and haze at a unit direction.
 * Weather runs in animation seconds independently of the optional solar clock. */
export function conditionsAt(world, up, seconds = 0, solarSeconds = 0) {
  const {climate, radius, seed} = world;
  const {minC = -100, maxC = 20, pressureKPa = 0, scaleHeight = 10000, lapseRate = 0} = climate;
  const ground = world.surface(up);
  const hour = 24 * wrap(.5 + solarSeconds/day(climate) + direction(climate)*latLon(up)[1]/360);
  const sunlight = Math.hypot(up[0], up[2])*Math.cos((hour-12)*Math.PI/12);
  const warmth = pressureKPa ? (1+sunlight)/2 : Math.pow(clamp(sunlight), .34);
  let temperatureC = mix(minC,maxC,warmth) - lapseRate*ground.height/1000;
  if (climate.polarCooling) temperatureC -= climate.polarCooling*Math.abs(up[1])**4;
  if (ground.heat) temperatureC = mix(temperatureC, 1270, ground.heat);
  const result = {hour, sunlight, temperatureC, pressureKPa: 0, windMps: 0, bearing: 0, haze: 0};
  if (!pressureKPa) return result;

  const [x,y,z] = up, key = seedKey(seed);
  const front = noise(x*radius + seconds*1600,y*radius,z*radius,142000,key+51);
  const gust = noise(x*radius,y*radius + seconds*65,z*radius,480,key+52);
  const intensity = clamp(.48 + .36*front + .24*gust + .12*sunlight);
  result.pressureKPa = pressureKPa*Math.exp(-ground.height/scaleHeight)*(1+.012*front);
  result.temperatureC += 2*front + .6*gust;
  result.windMps = (climate.windMps ?? 0) * (.2+1.6*intensity);
  result.bearing = (270 + 84*front + 36*gust + 360)%360;
  result.haze = clamp((climate.dust ?? 0) * (.7 + .6*intensity));
  return result;
}
