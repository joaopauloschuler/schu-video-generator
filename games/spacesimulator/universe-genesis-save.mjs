import {
  ACCORDS, BERTHS, BUILDINGS, DEPOT_LIMIT, GREEN, HOLD_LIMIT, HUB_PLOT, KIT, MAX_MONTH, PLOTS, RESOURCES,
  ROCKS, SETTLERS, SITES, WORLDS, check, checkPlot, emptyStock, integer, known, plainName, production,
} from './universe-industry.mjs';
import { restoreStellar } from './universe-stellar.mjs';
import { colonyGrid, portReport, restorePort } from './universe-ports.mjs';
import { reservations, restoreFreighters } from './universe-freight.mjs';

const record = value => value && typeof value === 'object' && !Array.isArray(value);

function restoreStock(raw, max) {
  check(record(raw) && Object.keys(raw).length === RESOURCES.length);
  const stock = emptyStock();
  for (const key of RESOURCES) {
    check(integer(raw[key],0,max));
    stock[key] = raw[key];
  }
  return stock;
}

function restoreSurveys(raw, g) {
  check(record(raw));
  const surveys = {}, mined = emptyStock();
  let months = 0;
  for (const [id,runs] of Object.entries(raw)) {
    check(known(ROCKS,id));
    const { seams } = ROCKS[id];
    check(Array.isArray(runs) && runs.length === seams.length);
    surveys[id] = Array.from(runs,(n,i) => {
      check(integer(n,0,seams[i].runs));
      const trips = seams[i].runs-n;
      months += trips*seams[i].months;
      for (const [key,amount] of Object.entries(seams[i].yield)) mined[key] += amount*trips;
      return n;
    });
  }
  check(months <= g.month);
  if (!g.colonies.mars) {
    for (const key of RESOURCES) check(g.hold[key] === mined[key]+(key === 'ore' ? 0 : KIT[key]));
  } else check(mined.ore >= KIT.ore);
  return surveys;
}

function restoreColony(raw, world, g) {
  if (raw === null) return null;
  check(record(raw) && known(SITES[world],raw.site));
  const { site,founded,progress,population } = raw;
  check(integer(founded,0,g.month));
  check(Array.isArray(raw.buildings) && raw.buildings.length <= PLOTS.length);
  const used = new Set();
  const buildings = Array.from(raw.buildings,b => {
    const { type,plot } = b;
    if (type === 'hub') check(plot === HUB_PLOT);
    else checkPlot(type,plot);
    check(!used.has(plot));
    used.add(plot);
    return { type,plot,name:plainName(b.name) };
  });
  check(used.has(HUB_PLOT));
  const stock = restoreStock(raw.stock,DEPOT_LIMIT);
  const port=restorePort(raw.port,founded,g.month);
  const {stellar,maxProgress}=restoreStellar(raw.stellar,portReport({port},g.month).core,founded,g.month);
  check(integer(progress,0,Math.min(GREEN,maxProgress)));
  const colony = { port,stellar,site,name:plainName(raw.name),founded,stock,population,progress,buildings };
  const grid = colonyGrid(colony,world,g);
  check(grid.power >= grid.demand);
  for (const type of Object.keys(grid.counts)) {
    check(grid.counts[type] <= (BUILDINGS[type].limit ?? PLOTS.length));
  }
  check(integer(population,6,production(colony,grid,emptyStock(),g.accord).beds));
  return colony;
}

/** Reconstruct a bounded plain-data save. Inbound cargo must fit even after reload. */
export function restoreGenesis(raw) {
  check(record(raw) && raw.version === 1 && integer(raw.month,0,MAX_MONTH));
  check(integer(raw.colonists,0,BERTHS) && known(ACCORDS,raw.accord));
  const g = {
    version:1,month:raw.month,accord:raw.accord,hold:restoreStock(raw.hold,HOLD_LIMIT),
    colonists:raw.colonists,colonies:{},
  };
  check(record(raw.colonies));
  for (const world of WORLDS) g.colonies[world] = restoreColony(raw.colonies[world],world,g);
  const { mars,proxima } = g.colonies;
  if (!mars) check(g.colonists === SETTLERS);
  if (proxima) check(mars && proxima.founded >= mars.founded);
  g.surveys = restoreSurveys(raw.surveys,g);
  g.freighters = restoreFreighters(g,raw.freighters);
  const incoming = reservations(g);
  for (const world of WORLDS) {
    if (!g.colonies[world]) continue;
    const { stock } = g.colonies[world];
    for (const key of RESOURCES) check(stock[key]+incoming[world][key] <= DEPOT_LIMIT);
  }
  return g;
}
