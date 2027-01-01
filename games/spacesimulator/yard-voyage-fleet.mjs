import { blueprintId, validateBlueprint } from './yard-blueprint.mjs';
import { restoreFlight } from './yard-flight.mjs';
import { createFleet } from './yard-fleet.mjs';
import { approachPilot, quickStart } from './yard-convoy.mjs';
import { advanceGenesis } from './universe-genesis.mjs';
import { atRoom, hullOf, muster } from './universe-watch.mjs';
import { earthPose, resumeOrbit } from './universe-save.mjs';
import { helmIssue } from './universe-voyage.mjs';
import { travelTo } from './universe-travel.mjs';

const changed='Voyage changed. Reload to resume.';

/** One Earth roster. Its local flight coordinates use the same frame as the voyage helm. */
export function voyageFleet(session) {
  let fleet=createFleet(session.storage), failure, pilot;
  const blocked=()=>failure || (pilot?.failed && changed) || session.store.issue() || helmIssue(session.voyage,'earth') ||
    (!fleet.current() ? changed : null);
  function issue() {
    return blocked() || (session.voyage.operations.active ? 'Park the current activity before using Fleet.' : null);
  }
  function guard() {
    const reason=issue();
    if (reason) throw new Error(reason);
  }
  function park(owner) {
    if (owner!==session.voyage) throw new Error(changed);
    const reason=blocked();
    if (reason) throw new Error(reason);
    session.update(v=>travelTo(v,'earth',{confirmed:true}));
  }

  function stop(reason) {
    // A rejected save may have changed live flight objects. Never fly or retry those objects.
    fleet=createFleet(session.storage);
    failure=reason+' Reload to resume the last saved fleet.';
    throw new Error(failure);
  }
  function edit(action,months=0) {
    guard();
    let result, applied=false;
    try {
      session.update(v=>{
        if (months) advanceGenesis(v.genesis,months);
        result=action(v);
        applied=true;
        if (!fleet.saved) throw new Error('Could not save this fleet.');
      });
    } catch (error) {
      if (applied || !fleet.current()) stop(error.message);
      throw error;
    }
    return result;
  }
  function transferIssue(ship) {
    const {id,flight:f}=ship;
    if (ship.mount || f.loads.length || fleet.children(id).length) return 'Release all attached craft first.';
    if (approachPilot(fleet,ship)) return 'End the approach first.';
    if (f.eva) return 'Board the vessel first.';
    if (ship.location!=='Earth orbit' || f.environment!=='orbit' || f.grounded || f.site || f.result) {
      return 'Choose a free vessel in Earth orbit.';
    }
    if (!f.health[f.blueprint.root]) return 'Repair the command root first.';
  }
  function exchange(id,owner) {
    if (pilot) throw new Error('Return to the hangar before changing flagships.');
    if (owner!==session.voyage) throw new Error(changed);
    return edit(v=>{
      const ship=fleet.get(id), reason=transferIssue(ship);
      if (reason) throw new Error(reason);
      const parked={id:v.fleetId ?? blueprintId(),name:v.flight.blueprint.name,flight:v.flight,
        location:'Earth orbit',mount:null,target:null};
      if (v.earthPose) parked.earthPose=v.earthPose;
      const blueprint=validateBlueprint({...ship.flight.blueprint,name:ship.name});
      v.flight=restoreFlight({...ship.flight,blueprint});
      v.fleetId=id;
      if (ship.earthPose!==undefined) v.earthPose=earthPose(resumeOrbit(v.flight,ship.earthPose));
      else delete v.earthPose;
      v.player=atRoom(blueprint.root,true);
      v.crew=muster(hullOf(v));
      return fleet.exchange(id,parked);
    });
  }

  function save() {
    guard();
    if (!fleet.save()) stop(session.store.reason || 'Could not checkpoint this flight.');
    return true;
  }
  function begin(checkpoint) {
    guard();
    if (pilot) throw new Error('Exit the current flight first.');
    pilot={checkpoint,failed:false,owner:session.voyage};
    return pilot;
  }
  function step(id,input) {
    // Storage events halt the live deck. Recheck the disk on actions, saves and owner changes.
    if (pilot?.failed || failure) throw new Error(failure || changed);
    if (session.voyage!==pilot?.owner) {
      guard();
      if (pilot) pilot.owner=session.voyage;
    }
    const event=fleet.step(id,input);
    if (event?.type==='docked' && !fleet.saved) stop(session.store.reason || 'Could not save docking.');
    return event;
  }
  return {
    get list(){return fleet.list;},
    get saved(){return !failure && fleet.saved;},
    get failed(){return !!failure;},
    get:id=>fleet.get(id),children:id=>fleet.children(id),ports:id=>fleet.ports(id),guidance:id=>fleet.guidance(id),
    issue,blocked,guard,park,transferIssue,exchange,step,save,begin,
    end:()=>{pilot=null;},
    launch:(bp,options)=>edit(()=>fleet.launch(bp,options),1),
    start:(kind,mode)=>edit(()=>quickStart(fleet,kind,mode),1),
    rename:(id,name)=>edit(()=>fleet.rename(id,name)),
    retire:id=>edit(()=>{
      const ship=fleet.get(id);
      if (ship.flight.eva || approachPilot(fleet,ship)) throw new Error('Board and end the approach first.');
      return fleet.retire(id);
    }),
    refit:(id,bp)=>edit(()=>{
      if (approachPilot(fleet,fleet.get(id))) throw new Error('End the approach before refitting.');
      return fleet.refit(id,bp);
    },1),
    rendezvous:(...args)=>edit(()=>fleet.rendezvous(...args)),
    cancel:id=>edit(()=>fleet.cancel(id)),
    stow:(id,source,options)=>edit(()=>fleet.stow(id,source,options),typeof source==='string'?0:1),
    release:id=>edit(()=>fleet.release(id)),
    service:id=>edit(()=>fleet.service(id),1),
    join:id=>edit(()=>fleet.join(id)),
  };
}
