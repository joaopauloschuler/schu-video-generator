import {
  ACCORDS, BUILDINGS, DEPOT_LIMIT, GREEN, HUB_PLOT, KIT, PHASES, PLOTS, RESOURCES, SETTLERS, SITES, WORLDS,
  BERTHS, destinationName, DESTINATIONS, HOLD_LIMIT, MAX_ADVANCE, MAX_MONTH, ROCKS,
  build, check, dismantle, emptyStock, integer, known, pay, plainName, production, settlement,
} from './universe-industry.mjs';
import { colonyGrid, removeSpoke, startPort } from './universe-ports.mjs';
import { fleetCommand, launchFreighter, reservations, stepFreight } from './universe-freight.mjs';
import { directWorks } from './universe-stellar.mjs';
import { restoreGenesis } from './universe-genesis-save.mjs';

export { BERTHS, destinationName, DESTINATIONS, HOLD_LIMIT, MAX_ADVANCE, MAX_MONTH, ROCKS };
export { ACCORDS, BUILDINGS, DEPOT_LIMIT, GREEN, HUB_PLOT, KIT, PHASES, PLOTS, RESOURCES, SETTLERS, SITES, WORLDS };
export { plotOutput } from './universe-industry.mjs';
export { MAX_FREIGHTERS, freighterReport, freighterStats } from './universe-freight.mjs';
export { restoreGenesis };
export { WORKS, BEAMS, TARGETS, stellarQuote, stellarReport, stellarHeat } from './universe-stellar.mjs';
export { SPOKES, AXLE, ANCHOR, PORT_MODULES, portFuel, portReport } from './universe-ports.mjs';

/** The landing tender travels with the flagship, even with a single-capsule design. */
export function createGenesis() {
  return {
    version:1,month:0,accord:'none',hold:{ ...KIT,ore:0 },colonists:SETTLERS,
    surveys:{},colonies:{ mars:null,proxima:null },freighters:[],
  };
}

/** Reveal a rock's finite seams only after its local survey. */
export function prospects(g, here) {
  return Object.entries(ROCKS).filter(([,rock]) => rock.here === here).map(([id,rock]) => {
    const remaining = g.surveys[id];
    const seams = remaining ? rock.seams.map((seam,i) => ({ ...seam,remaining:remaining[i] })) : null;
    return { id,name:rock.name,seams };
  });
}

export function setAccord(g, accord) {
  check(known(ACCORDS,accord) && accord !== 'none','Choose a known agreement.');
  check(g.accord === 'none' || g.accord === accord,'An agreement is already in force.');
  g.accord = accord;
}

/** Project local rates before freight. The exact forecast also includes deliveries and exports. */
export function colonyReport(g, world) {
  if (!WORLDS.includes(world) || !g.colonies[world]) return null;
  const colony = g.colonies[world], grid = colonyGrid(colony,world,g);
  const incoming = reservations(g)[world];
  const current = production(colony,grid,incoming,g.accord);
  // A project opening next month contributes to that month's rates, but its
  // beds and supplies are unavailable to orders placed today.
  const next = grid.nextProject === g.month+1
    ? production(colony,colonyGrid(colony,world,{ ...g,month:g.month+1 }),incoming,g.accord)
    : current;
  const nextPhase = PHASES[next.phase+1];
  return {
    ...grid,...next,beds:current.beds,output:current.output,
    incoming,stock:{ ...colony.stock },population:colony.population,progress:colony.progress,
    districts:Math.ceil(colony.population/24),freePower:grid.power-grid.demand,
    stage:PHASES[next.phase].name, nextStage:nextPhase?.name ?? null,
    monthsToStage:next.climate ? Math.ceil((nextPhase.at-colony.progress)/next.climate) : null,
  };
}

function checkAdvance(g, months) {
  check(integer(months,1,MAX_ADVANCE),`Advance 1 to ${MAX_ADVANCE} whole months.`);
  check(g.month + months <= MAX_MONTH,'Calendar limit reached.');
}

/** Advance the colony calendar in whole months only. No clocks or wall-time catch-up. */
export function advanceGenesis(g, months) {
  checkAdvance(g,months);
  const incoming = reservations(g);
  const settled = WORLDS.filter(world => g.colonies[world]).map(world => {
    const colony = g.colonies[world];
    return { colony,world,grid:colonyGrid(colony,world,g),reserved:incoming[world] };
  });
  for (let i=0; i<months; i++) {
    g.month++;
    for (const state of settled) {
      const { colony,world,reserved } = state;
      if (state.grid.nextProject === g.month) state.grid=colonyGrid(colony,world,g);
      const { grid } = state;
      const next = production(colony,grid,reserved,g.accord);
      colony.progress += next.climate;
      colony.population += next.change;
      colony.stock = next.stock;
    }
    stepFreight(g,incoming);
  }
  return { months };
}

function copyGenesis(g) {
  const copy = structuredClone({ ...g,freighters:[] });
  copy.freighters = g.freighters.map(ship => ({
    ...ship,order:ship.order && { ...ship.order },flight:ship.flight && { ...ship.flight },
  }));
  return copy;
}

/** Return the full future state. Only immutable Shipyard blueprints are shared. */
export function forecastGenesis(g, months) {
  const copy = copyGenesis(g);
  advanceGenesis(copy,months);
  return copy;
}

function expedition(g, here, { op,rock,seam }) {
  check(known(ROCKS,rock) && ROCKS[rock].here === here,'Choose a local asteroid.');
  const { seams } = ROCKS[rock];
  const remaining = g.surveys[rock];
  if (op === 'scan') {
    check(!remaining,'Survey already complete.');
    g.surveys[rock] = seams.map(item => item.runs);
    return {};
  }
  check(remaining,'Survey this asteroid before mining.');
  check(integer(seam,0,seams.length-1),'Choose a seam.');
  check(remaining[seam] > 0,'Seam exhausted. Choose another seam.');
  const plan = seams[seam];
  for (const [key,n] of Object.entries(plan.yield)) {
    check(g.hold[key]+n <= HOLD_LIMIT,`Unload ${key} at a settlement to free space.`);
  }
  advanceGenesis(g,plan.months);
  remaining[seam]--;
  for (const [key,n] of Object.entries(plan.yield)) g.hold[key] += n;
  return { months:plan.months,yield:plan.yield };
}

function found(g, here, { site,name }) {
  check(WORLDS.includes(here),'Fly to Mars or Proxima b to settle.');
  check(!g.colonies[here],'This world already has a settlement.');
  check(here === 'mars' || g.colonies.mars,'Establish the first settlement on Mars.');
  const chosen = site ?? Object.keys(SITES[here])[0];
  check(known(SITES[here],chosen),'Select a landing site.');
  const colony = settlement(chosen,plainName(name ?? SITES[here][chosen].name),g.month);
  check(g.colonists >= SETTLERS,`Embark ${SETTLERS} colonists first.`);
  pay(g.hold,KIT);
  g.colonists -= SETTLERS;
  g.colonies[here] = colony;
  return { cost:KIT,colonists:SETTLERS };
}

/** Only a flagship in local orbit can transfer people and actual stores. */
function transfer(g, here, cmd) {
  const colony = g.colonies[here], unload = cmd.op === 'unload';
  let { cargo = {},colonists = 0 } = cmd;
  if (cmd.op === 'embark') {
    cargo = emptyStock();
    for (const key of RESOURCES) cargo[key] = Math.max(0,KIT[key]-g.hold[key]);
    colonists = Math.max(0,SETTLERS-g.colonists);
  }
  check(integer(colonists,0,BERTHS),'Choose a whole number of settlers.');
  check(cargo && typeof cargo === 'object' && !Array.isArray(cargo),'Choose a cargo manifest.');
  check(colonists || Object.values(cargo).some(n => n > 0),'Manifest empty or landing kit already aboard.');
  const manifest = emptyStock();
  const incoming = reservations(g)[here];
  for (const [key,n] of Object.entries(cargo)) {
    check(RESOURCES.includes(key) && integer(n,0,HOLD_LIMIT),'Choose a valid resource and whole load.');
    const room = unload ? DEPOT_LIMIT-incoming[key]-colony.stock[key] : HOLD_LIMIT-g.hold[key];
    check(n <= room,`Room for ${room} more ${key}.`);
    manifest[key] = n;
  }
  const passengers = g.colonists + (unload ? -colonists : colonists);
  const residents = colony.population + (g.colonists-passengers);
  check(integer(passengers,0,BERTHS),'Check the passengers aboard and free berths.');
  check(residents >= 6,'Keep at least six residents at the landing hub.');
  check(residents <= colonyReport(g,here).beds,'Build more housing before disembarking.');
  pay(unload ? g.hold : colony.stock,manifest);
  const target = unload ? colony.stock : g.hold;
  for (const key of RESOURCES) target[key] += manifest[key];
  g.colonists = passengers;
  colony.population = residents;
  return { cargo:manifest,colonists };
}

function command(g, here, cmd) {
  check(destinationName(here),'Choose the current orbit.');
  const local = ['load','unload','embark'].includes(cmd.op);
  if (local || cmd.op === 'found') {
    check(cmd.world === undefined || cmd.world === here,'Enter local orbit before transferring settlers or cargo.');
  }
  switch (cmd.op) {
    case 'advance': return advanceGenesis(g,cmd.months);
    case 'scan': case 'mine': return expedition(g,here,cmd);
    case 'found': return found(g,here,cmd);
    case 'order': case 'stop': case 'retire': return fleetCommand(g,cmd);
  }
  const world = cmd.world ?? here;
  check(WORLDS.includes(world) && g.colonies[world],'Select an established settlement.');
  if (local) return transfer(g,here,cmd);
  const colony = g.colonies[world], grid = colonyGrid(colony,world,g);
  switch (cmd.op) {
    case 'stellar': case 'retune': return directWorks(colony,grid.port.core,g.month,cmd);
    case 'port': return startPort(colony,g.month,cmd);
    case 'removeSpoke': return removeSpoke(g,world,cmd.slot);
    case 'build': return build(colony,grid,cmd);
    case 'dismantle': return dismantle(colony,grid,cmd.plot);
    case 'rename': {
      const target = cmd.plot === undefined ? colony : colony.buildings.find(b => b.plot === cmd.plot);
      check(target,'Select an existing structure.');
      target.name = plainName(cmd.name);
      return {};
    }
    case 'ship':
      check(grid.counts.factory,'Build an orbital factory to assemble a freighter.');
      return launchFreighter(g,world,cmd);
    default: throw new Error('Unknown Genesis command.');
  }
}

/** Mutate the existing campaign after checking each precondition. Invalid orders throw. */
export function performGenesis(g, here, cmd) {
  return { months:0,...command(g,here,cmd) };
}

/** Check a proposed order against the same rules without touching the campaign. */
export function previewGenesis(g, here, cmd) {
  try {
    return { ok:true,...performGenesis(copyGenesis(g),here,cmd) };
  } catch (error) {
    return { ok:false,reason:error.message };
  }
}
