import { distance, latLon } from 'vidgen/planet-surface';
import { motorwayWorld } from 'vidgen/planet-motorway-view';
import { createEarth } from 'vidgen/planet-network-world';
import { settlementPlan, settledWorld, starterPlan } from 'vidgen/planet-settlements';
import { headingDegrees } from './mars-explorer-rover.mjs';

const limit = 24;
const valid = (n,max) => Number.isFinite(n) && Math.abs(n) <= max;
export const validName = s => typeof s === 'string' && s.length <= 24 && /^[\p{L}\p{N}][\p{L}\p{N}\p{M} ._'-]*$/u.test(s);

function encroaches(plan,town,radius) {
  if (distance(plan.up,town.up,radius) > plan.maxZ+town.maxZ+1800) return false;
  for (let z = 0; z <= plan.maxZ+200; z += 300) {
    const p = plan.pose(0,z).up;
    if (distance(town.up,p,radius) > town.maxZ+1400) continue;
    const {x,z:along} = town.local(p);
    if (Math.abs(x) < 1300 && along > -1300 && along < town.maxZ+1300) return true;
  }
  return false;
}

function survey(world,plan,others,expanding) {
  const {up,pose,zones,maxZ} = plan;
  if (world.isLiquid(up)) return 'Choose a dry landing site.';
  if (world.ground(up,12).slope > .4) return 'Move to gentler terrain.';
  // A rotated neighbour can fail its own survey on reload after this plan expands.
  if (others.some(town => encroaches(plan,town,world.radius) ||
      expanding && encroaches(town,plan,world.radius))) return 'Leave more space between settlements.';
  if (world.vents) for (let z = 0; z <= maxZ+200; z += 300) {
    const p = pose(0,z).up;
    if (world.vents.some(v => distance(v.up,p,world.radius) < 1800)) return 'Move farther from the vents.';
  }
  if (world.liquid) {
    for (const [left,right,back,front] of zones) {
      for (let x = left; x <= right+40; x += 40) {
        for (let z = back; z <= front+40; z += 40) {
          if (world.isLiquid(pose(x,z).up)) return 'The site crosses water. Choose a spot farther inland.';
        }
      }
    }
  }
}

/** Keep development separate from the active expedition, including on launch and restart. */
export function createSettlements(base,storage = () => localStorage,road) {
  const key = 'schu.'+base.id+'-explorer.settlements.v1';
  const initial = starterPlan(base), starter = initial?.site;
  const towns = initial ? [initial] : [];
  const player = () => towns.filter(t => t.site !== starter && !t.city && !road?.towns.includes(t));
  let saved = true;

  function plan(record,replacing) {
    const {lat,lon,heading,name,level} = record ?? {};
    if (!valid(lat,90) || !valid(lon,180) || !valid(heading,360) || heading < 0 || ![1,2,3].includes(level))
      return {error:'Invalid site.'};
    if (!validName(name)) return {error:'Start with a letter or number. Use up to 24 characters.'};
    const others = towns.filter(t => t !== replacing);
    if (!replacing && player().length >= limit) return {error:'This world has reached its settlement limit.'};
    if (!replacing && others.some(t => t.site.name.toLowerCase() === name.toLowerCase()))
      return {error:'Choose a different settlement name.'};
    const site = {id:'town-'+lat+','+lon,name,lat,lon,heading,level,icon:'city'};
    const town = settlementPlan(base,site);
    const error = survey(base,town,others,!!replacing);
    return error ? {error} : {town};
  }
  try {
    const data = JSON.parse(storage().getItem(key));
    if (Array.isArray(data)) for (const record of data.slice(0,limit)) {
      const {town} = plan(record);
      if (town) towns.push(town);
    }
  } catch { saved = false; }

  // Register the permanent towns after loading older player records.
  let world;
  if (base.id === 'earth') {
    world = createEarth(base,{towns,road});
    road = world.motorway;
  } else if (road) {
    towns.push(...road.towns);
    world = motorwayWorld(base,road,towns);
  } else world = settledWorld(base,towns);

  function build(record,replacing,occupied) {
    const result = plan(record,replacing);
    if (result.error) return result;
    // Screen new foundations only. Always keep towns from older saves.
    if (road) for (const [left,right,back,front] of result.town.zones) {
      for (let z = back; z <= front+100; z += 100) {
        for (let x = left; x <= right+100; x += 100) {
          const up = result.town.pose(x,z).up;
          if (world.network?.locate(up)) return {error:'Leave room for the motorway and its approaches.'};
          if (road.project(up))
            return {error:'Leave room for the '+road.number+' and its approaches.'};
        }
      }
    }
    for (const axis of occupied) {
      const point = result.town.local(axis);
      if (point && result.town.buildings.some(b => Math.abs(point.x-b.x) < b.width/2+4.5 &&
        Math.abs(point.z-b.z) < b.depth/2+4.5)) return {error:'A vehicle occupies a building site. Move before building.'};
    }
    if (replacing) towns[towns.indexOf(replacing)] = result.town;
    else towns.push(result.town);
    try {
      storage().setItem(key,JSON.stringify(player().map(t => t.site)));
      saved = true;
    } catch { saved = false; }
    return result;
  }
  return {world,towns,starter,
    get saved() { return saved; },
    found(name,pose,occupied = []) {
      if (typeof name !== 'string') return {error:'Enter a settlement name.'};
      const [lat,lon] = latLon(pose.up);
      return build({lat,lon,heading:headingDegrees(pose),name:name.trim(),level:1},null,occupied);
    },
    grow(town,occupied = []) {
      if (!player().includes(town) || town.site.level >= 3) return {error:'Fully developed.'};
      return build({...town.site,level:town.site.level+1},town,occupied);
    },
    nearest(up) {
      let nearest, range = Infinity;
      for (const town of towns) {
        const d = distance(up,town.up,world.radius);
        if (d < range) { nearest = town; range = d; }
      }
      return {town:nearest,range};
    },
  };
}
