import { sameDesign } from './yard-blueprint.mjs';
import { createFlight, inspectFlight, placeInOrbit, restoreFlight } from './yard-flight.mjs';
import { createIonFlight } from './yard-ion.mjs';
import { placeOnGround } from './yard-launch.mjs';
import { vehicle } from './yard-engineering.mjs';
import { startRoundTrip } from './yard-roundtrip.mjs';
import { flightCheckpoint, readCheckpoint } from './yard-checkpoint.mjs';
import { canCross, finishAssignments, hullOf } from './universe-watch.mjs';
import { advanceGenesis } from './universe-genesis.mjs';
import { earthFlight, helmIssue, SHIPYARD_FLIGHT, voyageFromEarth } from './universe-voyage.mjs';

export function sameHull(a,b) {
  return sameDesign({...a,id:b.id,name:b.name},b);
}

function deploy(bp,options,source) {
  const hover=options.field==='hover';
  const flight=options.ion ? createIonFlight(bp,options) :
    createFlight(bp,hover ? {...options,site:'orbit',orbitSpeed:0} : options);
  if (source) {
    // Move this hull to the chosen launch fixture. Loaded mass sets the stand height.
    const {position,velocity,quaternion,omega,site,environment,grounded,altitudeGravity,gravity,field,mode,budget}=flight;
    Object.assign(flight,restoreFlight(source),{position,velocity,quaternion,omega,site,environment,
      grounded,altitudeGravity,gravity,field,mode,budget});
    if (grounded) placeOnGround(flight,vehicle(flight.blueprint,flight));
    else if (site) placeInOrbit(flight,velocity);
  }
  if (hover) flight.field='hover';
  const report=inspectFlight(flight);
  if (!report.canLaunch) throw new Error(report.errors.join(' '));
  if ((hover || options.ion) && !(report.contra?.relief>=.999999)) {
    throw new Error('Add heat sources or lift devices to hover at 200 km.');
  }
  return {flight,trip:options.roundTrip ? startRoundTrip(flight) : null};
}

export function needsTow(f) {
  return !f.ion && f.environment!=='orbit';
}

function orbitalFrame(f) {
  const ship=restoreFlight({...f,eva:null,result:f.ion ? null : f.result});
  if (f.ion) {
    delete ship.gravity;
    Object.assign(ship,{site:'orbit',environment:'orbit',grounded:false});
  } else if (needsTow(f)) {
    ship.result=null;
    placeInOrbit(ship);
  }
  return ship;
}

/** Reserve one physical ship. A checkpoint and the blocked orbital frame always change together. */
export function earthDeployments(session) {
  const {store}=session;
  const initial=!store.saved && session.voyage?.here==='earth' ? session.voyage : null;
  const first=()=>!!initial && session.voyage===initial && !store.saved && !reserved();
  const reserved=()=>session.storage().getItem(SHIPYARD_FLIGHT);
  const changed='Voyage changed. Reload to resume.';

  function guard(current) {
    if (current!==session.voyage) throw new Error(changed);
    const issue=store.issue() || helmIssue(current,'earth');
    if (issue) throw new Error(issue);
  }

  function run(data,owner) {
    const {flight}=data;
    function update(live,release,confirmed) {
      if (session.voyage!==owner || !reserved() || !release && live.flight!==flight) throw new Error(changed);
      if (release && flight.eva) throw new Error('Board the ship before returning to Universe.');
      if (release && needsTow(flight) && !confirmed) throw new Error('Confirm the one-month tow to Earth orbit.');
      const text=release ? null : flightCheckpoint(live);
      if (text===reserved()) {
        const issue=store.issue();
        if (issue) throw new Error(issue);
        return;
      }
      owner=session.update((v,records)=>{
        records.removeItem(SHIPYARD_FLIGHT);
        if (release && needsTow(flight)) advanceGenesis(v.genesis,1);
        write(v,records,flight,text);
      });
    }
    return {...data,checkpoint:s=>update(s,false),finish:confirmed=>update(null,true,confirmed)};
  }

  function write(v,records,flight,text) {
    const staged=v.operations.active?.kind==='shipyard' && !sameDesign(v.flight.blueprint,flight.blueprint);
    v.operations.active=null;
    const next=voyageFromEarth(orbitalFrame(flight),v);
    if (staged) {
      // Staging only displaces officers whose room, target or doorway went with the stage.
      const hull=hullOf(next);
      next.crew=next.crew.map(person=>{
        const prior=v.crew.find(c=>c.id===person.id);
        if (!prior || !hull.byId.has(prior.room) || !hull.byId.has(prior.target) ||
            prior.next && !canCross(next,prior.room,prior.next)) return person;
        return {...prior,remote:person.remote};
      });
      finishAssignments(next);
    }
    Object.assign(v,next);
    if (!text) return;
    delete v.earthPose;
    records.setItem(SHIPYARD_FLIGHT,text);
    const stage=flight.ion ? 'Ion flight' : flight.result || (flight.eva ? 'EVA' :
      flight.grounded ? 'Ground' : flight.environment==='air' ? 'Air' : 'Orbit');
    v.operations.active={kind:'shipyard',id:flight.site ?? 'ion',here:'earth',stage,elapsed:flight.elapsed};
  }

  function resume() {
    const current=session.voyage;
    const issue=store.issue() || helmIssue(current && {...current,operations:null},'earth');
    if (issue) throw new Error(issue);
    const text=reserved();
    if (!text) throw new Error('No Shipyard flight to resume.');
    return run(readCheckpoint(text),current);
  }

  /** Quote before replacing a hull, moving it to another launch site or parking an activity. */
  function prepare(bp,options={site:'orbit'}) {
    const current=session.voyage;
    guard(current);
    const source=current.flight, fresh=first(), active=current.operations.active;
    const same=bp && !fresh && sameHull(source.blueprint,bp);
    const data=bp ? deploy(bp,options,same ? source : null) : {flight:earthFlight(current)};
    const {flight}=data;
    const messages=[];
    if (active && active.kind!=='shipyard') messages.push('Park '+active.id+' to fly over Earth.');
    if (bp && !fresh) {
      const site=options.ion ? 'ion flight' : {pad:'the launchpad',runway:'Runway 36',orbit:'200 km'}[flight.site];
      messages.push(same ?
        'Move '+source.blueprint.name+' to '+site+' in one month. Stores and damage carry over.' :
        'Retire '+source.blueprint.name+' and commission '+bp.name+' at '+site+' in one month. The retiring ship and its stores are lost. Crew take new stations.');
    }
    function launch(confirmed=false,helm=false) {
      guard(current);
      if (messages.length && !confirmed) throw new Error('Confirm the change of flight first.');
      const owner=session.update((v,records)=>{
        if (bp && !fresh) advanceGenesis(v.genesis,1);
        if (bp && !same) delete v.fleetId;
        write(v,records,flight,helm ? null : flightCheckpoint(data));
      });
      if (!helm) return run(data,owner);
    }
    return {message:messages.join(' '),launch};
  }
  return {first,prepare,resume,reserved};
}
