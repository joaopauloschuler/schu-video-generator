import { exoplanet } from 'vidgen/planet-exoplanets';
import { WORLDS } from 'vidgen/planet-worlds';
import { GIANTS } from 'vidgen/planet-giants';
import { latLon } from 'vidgen/planet-surface';
import { ASCENT_SECONDS, createFlight } from 'vidgen/planet-flight';
import { atStop } from './mars-explorer-motorway.mjs';
import { terminal } from './mars-explorer-aircraft.mjs';

export const destinations = [...WORLDS,...GIANTS];
export const LEG_SECONDS = 6;

export function destination(id) {
  return destinations.find(body => body.id === id) ?? exoplanet(id);
}

/** A spaceport can serve a surface vehicle even in vacuum. */
export function departurePad(flight) {
  if (flight.dive || flight.race || flight.mode === 'journey' && !flight.journey.arrived ||
      flight.mode === 'motorway' && !atStop(flight.rover.world.motorway,flight.motorway)) return;
  const station = flight.plane ?? terminal(flight.rover,true);
  if (station?.dock !== 'spaceport') return;
  const {town} = station, {x,z} = town.spaceport;
  return {town,...town.pose(x,z)};
}

/** The destination boots its own terrain and sky. Keep only catalogue ids in the handoff. */
export function arrivalURL(href, from, to, ship) {
  const url = new URL(href);
  url.searchParams.delete('lat');
  url.searchParams.delete('lon');
  url.searchParams.delete('motorway');
  url.searchParams.set('world',to.id);
  url.searchParams.set('from',from.id);
  if (ship) url.searchParams.set('ship',ship);
  else url.searchParams.delete('ship');
  return url;
}

export function readArrival(url,world) {
  const from = destination(url.searchParams.get('from'));
  if (from && from.id !== world.id) return {from,ship:url.searchParams.get('ship') || ''};
}

/** Sample the ordinary ascent from the actual pad, then coast away from the globe. */
export function departure(world,pad) {
  if (!pad) return () => null;
  const [lat,lon] = latLon(pad.up);
  const path = createFlight({lat,lon},world);
  path.restoreTouchdown(pad);
  path.launch(3.2*world.radius);
  return seconds => seconds < ASCENT_SECONDS ? path.sample(seconds) : null;
}
