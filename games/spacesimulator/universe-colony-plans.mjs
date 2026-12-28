import { BERTHS, BUILDINGS, HOLD_LIMIT, KIT, PLOTS, SETTLERS, WORLDS, WORKS, colonyReport, forecastGenesis, freighterReport } from './universe-genesis.mjs';
import { DESTINATIONS } from './universe-voyage.mjs';
import { number } from './yard-ui.mjs';

export const signed = n => (n>0?'+':'')+number(n);
export const goods = values => Object.entries(values).filter(([,n]) => n).map(([k,n]) => n+' '+k).join(' · ');
export const duration = months => months%12 ? months+' mo' : months/12+' yr';

export function freePlot(colony,type) {
  const free=PLOTS.filter(p=>!!BUILDINGS[type].orbit===p.orbit && !colony.buildings.some(b=>b.plot===p.id));
  return (free.find(p=>p.bonus===type) ?? free.find(p=>!p.bonus) ?? free[0])?.id;
}

export function tenderTarget(g,key) {
  const settlers=key==='people';
  if (g.colonies.proxima) return settlers?BERTHS:HOLD_LIMIT;
  return settlers?SETTLERS:KIT[key];
}

// Keep the next useful project selected while the warehouses fill. The player
// can always choose a different location or project.
export function project(g,world) {
  const { counts,freePower,population,beds,nextStage }=colonyReport(g,world);
  const colony=g.colonies[world];
  const proposals=['factory','observatory','climate','farm','life'];
  const type=proposals.find(t=>!counts[t] && (t!=='climate' || nextStage) && freePlot(colony,t)!=null)
    ?? (population===beds?'habitat':'mine');
  const powered=freePower+BUILDINGS[type].power>=0 ? type : 'reactor';
  const plot=freePlot(colony,powered);
  return plot==null ? {plot:12} : {type:powered,plot};
}

export function snapshot(g) {
  return {
    month:g.month,
    colonies:WORLDS.filter(world=>g.colonies[world]).map(world=>({ world,...colonyReport(g,world) })),
    delivered:g.freighters.reduce((sum,ship)=>sum+ship.delivered,0),
    positions:g.freighters.map(ship=>position(g,ship)),
  };
}

// Coordinates run from Mars (0) to Proxima (1). Use the original flight's
// actual leg length, since an accord may have changed the next flight.
export function position(g,ship) {
  const leg=ship.flight;
  const distance=leg ? 1-Math.abs(leg.arrive-g.month)/(leg.returns-leg.arrive) : 0;
  return {id:ship.id,x:ship.home==='mars'?distance:1-distance};
}

export function elapsed(before,g) {
  const after=snapshot(g);
  const events=[duration(g.month-before.month)+' elapsed'];
  for (const prior of before.colonies) {
    const c=after.colonies.find(({world})=>world===prior.world), changes=[];
    const opened=c.port.modules.filter(m=>m.online && m.end>before.month).length;
    if (opened) changes.push(opened+(opened===1?' station module online':' station modules online'));
    for (const job of c.stellar.jobs) {
      if (job.online && job.end>before.month) changes.push(WORKS[job.type].name+' online');
      else if (job.type==='swarm' && c.stellar.bands>prior.stellar.bands) changes.push(c.stellar.bands+' / 3 Dyson bands online');
    }
    if (c.phase!==prior.phase) changes.push(c.stage);
    if (c.population!==prior.population) changes.push(signed(c.population-prior.population)+' residents');
    if (c.shortages.length) changes.push('Short on '+c.shortages.join(' and '));
    if (c.blocked.length) changes.push('Climate needs '+c.blocked.join(' and '));
    if (!changes.length && c.rates.parts) changes.push(number(c.stock.parts)+' parts stocked');
    if (changes.length) events.push(DESTINATIONS[c.world]+' · '+changes.join(', '));
  }
  if (after.delivered>before.delivered) events.push(number(after.delivered-before.delivered)+' units delivered');
  return events.join('   /   ');
}

/** Advance a copy of the whole network, including competing reservations. */
export function forecast(g,ship) {
  const report=freighterReport(g,ship.id);
  const months=report.eta ? report.eta-g.month : report.months;
  const future=forecastGenesis(g,months);
  const next=future.freighters.find(s=>s.id===ship.id);
  const units=next.delivered-ship.delivered;
  return {months,units,status:freighterReport(future,ship.id).status};
}
