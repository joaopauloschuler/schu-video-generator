import { destination, destinations } from '../../src/vidgen/data/web/modules/planet-worlds.js';

export const DESTINATIONS = Object.freeze({
  ...Object.fromEntries(destinations.map(({id,name})=>[id,name])),proxima:'Proxima b',ember:'Ember',
});

export function destinationName(id) {
  return known(DESTINATIONS,id) ? DESTINATIONS[id] : destination(id)?.name;
}

export const WORLDS = ['mars','proxima'];
export const RESOURCES = ['ore','parts','fuel','food','oxygen'];
export const DEPOT_LIMIT = 1200;
export const SETTLERS = 12;
export const KIT = { ore:56, parts:32, fuel:8, food:12, oxygen:12 };

export const HOLD_LIMIT = 384;
export const BERTHS = 48;
export const MAX_ADVANCE = 6000;
export const MAX_MONTH = 1e12;

export const ROCKS = {
  cinder: { here:'saturn',name:'Cinder',seams:[
    { name:'Iron spine',months:1,runs:3,yield:{ ore:64 } },
    { name:'Nickel core',months:3,runs:2,yield:{ ore:88,parts:16 } },
  ] },
  rime: { here:'saturn',name:'Rime',seams:[
    { name:'Frost vents',months:1,runs:4,yield:{ fuel:32,oxygen:24 } },
    { name:'Buried metal',months:2,runs:2,yield:{ ore:56,fuel:18 } },
  ] },
  flint: { here:'mars',name:'Flint',seams:[
    { name:'Rubble fan',months:2,runs:3,yield:{ ore:60 } },
    { name:'Silicate band',months:4,runs:2,yield:{ ore:40,parts:32 } },
  ] },
  pearl: { here:'proxima',name:'Pearl',seams:[
    { name:'Cobalt mantle',months:2,runs:3,yield:{ ore:56,parts:20 } },
    { name:'Ammonia ice',months:1,runs:4,yield:{ oxygen:36,fuel:28 } },
  ] },
};

export const SITES = {
  mars: {
    borealis: { name:'Borealis Shelf', output:{ fuel:2 } },
    tharsis: { name:'Tharsis Ridge', output:{ ore:2 } },
  },
  proxima: {
    dawn: { name:'Dawn Sound', output:{ food:3 } },
    dusk: { name:'Twilight Crater', output:{ ore:3 } },
  },
};

export const BUILDINGS = {
  hub: { name:'Landing hub', cost:{ ore:24,parts:12 }, power:10, beds:24,
    output:{ ore:6,parts:1,fuel:2,food:3,oxygen:3 } },
  reactor: { name:'Fission plant', cost:{ ore:20,parts:14 }, power:16 },
  habitat: { name:'Habitat', cost:{ ore:16,parts:10 }, power:-2, beds:120 },
  farm: { name:'Hydroponics', cost:{ ore:8,parts:8 }, power:-2, output:{ food:9 } },
  life: { name:'Life support', cost:{ ore:8,parts:8 }, power:-2, output:{ oxygen:9 } },
  mine: { name:'Surface quarry', cost:{ ore:8,parts:12 }, power:-2, output:{ ore:10 } },
  refinery: { name:'Ice refinery', cost:{ ore:12,parts:10 }, power:-2, output:{ fuel:6 } },
  factory: { name:'Orbital factory', orbit:true, cost:{ ore:20,parts:20 }, power:-4,
    input:{ ore:2 }, output:{ parts:3 } },
  climate: { name:'Climate array', limit:1, cost:{ ore:60,parts:64 }, power:-7,
    input:{ parts:3,fuel:2 }, requires:'factory', effect:'Reshape the planet over 150 years.' },
  observatory: { name:'Radio observatory', limit:1, cost:{ ore:16,parts:20 }, power:-3,
    effect:'Listen for signals and accelerate climate work by 50%.' },
};

export const HUB_PLOT = 12;
const seams = { 1:'mine', 4:'life', 10:'refinery', 18:'farm', 21:'mine', 24:'farm' };
export const PLOTS = Array.from({ length:29 }, (_,id) => ({
  id, orbit:id >= 25, x:id%5-2, z:Math.floor(id/5)-2, bonus:seams[id] ?? null,
}));

export const PHASES = [
  { name:'Sealed frontier', at:0, beds:0, output:{} },
  { name:'Cloud cover', at:360, beds:12, output:{ food:2 } },
  { name:'Open water', at:1080, beds:48, output:{ food:6,oxygen:3 } },
  { name:'Grasslands', at:2160, beds:144, output:{ food:12,oxygen:12 } },
  { name:'Breathable forests', at:3600, beds:360, output:{ food:30,oxygen:30 } },
];
export const GREEN = PHASES.at(-1).at;

export const ACCORDS = {
  none: { name:'Independent' },
  exchange: { name:'Exchange', effect:'New freight trips take half the time.' },
  stewardship: { name:'Stewardship', effect:'Double population growth within local limits.' },
  autonomy: { name:'Autonomy', effect:'Each hub produces two extra ship components per month.' },
};

export function freezeCatalog(value) {
  for (const entry of Object.values(value)) {
    if (entry && typeof entry === 'object') freezeCatalog(entry);
  }
  return Object.freeze(value);
}

freezeCatalog({ WORLDS,RESOURCES,KIT,ROCKS,SITES,BUILDINGS,PLOTS,PHASES,ACCORDS });

export function check(valid, message = 'Invalid Genesis save.') {
  if (!valid) throw new Error(message);
}

export function plainName(value) {
  check(typeof value === 'string' && value.trim() && value.length <= 64 && !/[<>\p{Cc}]/u.test(value),
    'Use a plain name of 1 to 64 characters.');
  return value.trim();
}

export const integer = (n, low, high) => Number.isSafeInteger(n) && n >= low && n <= high;
export const known = (catalog, id) => typeof id === 'string' && Object.hasOwn(catalog,id);
export const emptyStock = () => ({ ore:0,parts:0,fuel:0,food:0,oxygen:0 });

export function pay(stock, cost) {
  for (const [key,n] of Object.entries(cost)) {
    check(stock[key] >= n, `Need ${n-stock[key]} more ${key}.`);
  }
  for (const [key,n] of Object.entries(cost)) stock[key] -= n;
}

export function settlement(site, name, month) {
  const stock = { ...KIT };
  pay(stock,BUILDINGS.hub.cost);
  return {
    site, name, founded:month, stock, population:SETTLERS, progress:0, port:[], stellar:[],
    buildings:[{ type:'hub',plot:HUB_PLOT,name:BUILDINGS.hub.name }],
  };
}

/** Return actual passive production after the selected plot's 50% terrain bonus. */
export function plotOutput(type, plot) {
  const output = { ...BUILDINGS[type].output };
  if (PLOTS[plot].bonus === type) {
    for (const key of Object.keys(output)) output[key] += Math.ceil(output[key]/2);
  }
  return output;
}

function addOutput(stock, output) {
  for (const key in output) stock[key] += output[key];
}

/** Cache fixed infrastructure for a calendar advance. Climate bonuses change during the run. */
export function infrastructure(colony, world, accord) {
  const output = emptyStock(), counts = {};
  addOutput(output,SITES[world][colony.site].output);
  if (accord === 'autonomy') output.parts += 2;
  let power = 0, demand = 0, beds = 0;
  for (const { type,plot } of colony.buildings) {
    const spec = BUILDINGS[type];
    counts[type] = (counts[type] ?? 0)+1;
    if (spec.power > 0) power += spec.power;
    else demand -= spec.power;
    beds += spec.beds ?? 0;
    if (spec.output && !spec.input) addOutput(output,plotOutput(type,plot));
  }
  return { output,counts,power,demand,beds };
}

export function checkPlot(type, plot) {
  check(known(BUILDINGS,type) && type !== 'hub','Choose a new structure.');
  check(integer(plot,0,PLOTS.length-1) && plot !== HUB_PLOT,'Choose a free plot outside the hub.');
  check(!!BUILDINGS[type].orbit === PLOTS[plot].orbit,
    BUILDINGS[type].orbit ? 'Select an orbital berth.' : 'Select a surface plot.');
}

export function build(colony, grid, { type,plot,name }) {
  checkPlot(type,plot);
  check(!colony.buildings.some(b => b.plot === plot),'Choose an empty plot.');
  const spec = BUILDINGS[type];
  check(!spec.limit || !grid.counts[type],`${spec.name} already built.`);
  if (spec.requires) check(grid.counts[spec.requires],`Build ${BUILDINGS[spec.requires].name} first.`);
  check(grid.power + spec.power >= grid.demand,'Build a fission plant for more power.');
  const building = { type,plot,name:plainName(name ?? spec.name) };
  pay(colony.stock,spec.cost);
  colony.buildings.push(building);
  return { building:{ ...building },cost:spec.cost };
}

export function dismantle(colony, grid, plot) {
  const index = colony.buildings.findIndex(b => b.plot === plot);
  check(index >= 0 && plot !== HUB_PLOT,'Choose a structure outside the hub.');
  const spec = BUILDINGS[colony.buildings[index].type];
  check(grid.power - spec.power >= grid.demand,'Keep enough power for the remaining structures.');
  const phase = phaseOf(colony);
  check(colony.population <= grid.beds + PHASES[phase].beds - (spec.beds ?? 0),
    'Move residents or build another habitat first.');
  colony.buildings.splice(index,1);
}

const phaseOf = colony => PHASES.findLastIndex(stage => stage.at <= colony.progress);

/** Project a single month. Local production precedes freight arrivals and departures. */
export function production(colony, grid, reserved, accord) {
  const phase = phaseOf(colony), stage = PHASES[phase];
  const stock = { ...colony.stock }, output = { ...grid.output };
  addOutput(output,stage.output);
  addOutput(stock,output);
  const factory = BUILDINGS.factory;
  const runs = Math.min(grid.counts.factory ?? 0, Math.floor(stock.ore/factory.input.ore),
    Math.max(0,Math.floor((DEPOT_LIMIT-reserved.parts-stock.parts)/factory.output.parts)));
  stock.ore -= runs*factory.input.ore;
  stock.parts += runs*factory.output.parts;

  const wantsClimate = grid.counts.climate && colony.progress < GREEN;
  const input = BUILDINGS.climate.input;
  const blocked = wantsClimate ? Object.keys(input).filter(key => stock[key] < input[key]) : [];
  let climate = grid.stellar?.climate ?? 0;
  if (wantsClimate && !blocked.length) {
    stock.fuel -= input.fuel;
    stock.parts -= input.parts;
    climate += grid.counts.observatory ? 3 : 2;
  }

  climate = Math.min(GREEN-colony.progress,climate);
  const beds = grid.beds + stage.beds;
  const residents = colony.population, need = Math.ceil(residents/12);
  const shortages = [];
  let capacity = beds;
  for (const key of ['food','oxygen']) {
    if (stock[key] < need) shortages.push(key);
    stock[key] = Math.max(0,stock[key]-need);
    // Families expand on local output or at least one year of stored surplus.
    capacity = Math.min(capacity,12*(output[key]+Math.floor(stock[key]/12)));
  }
  const growth = (1+Math.floor(residents/48)) * (accord === 'stewardship' ? 2 : 1);
  const change = shortages.length ? -Math.ceil(residents/24) : Math.max(0,Math.min(capacity-residents,growth));
  const rates = {};
  for (const key of RESOURCES) {
    stock[key] = Math.min(stock[key], DEPOT_LIMIT-reserved[key]);
    rates[key] = stock[key]-colony.stock[key];
  }
  return { phase,beds,need,capacity,change,stock,output,rates,runs,climate,blocked,shortages };
}
