import test from 'node:test';
import assert from 'node:assert/strict';
import { odyssey } from './odyssey.mjs';
import { proximaJourney } from './proxima.mjs';
import { europaJourney } from './europa.mjs';
import { marsJourney } from './mars.mjs';
import { titanJourney, titanExploration, titanAtlas } from './titan.mjs';
import { pilotLog, MISSIONS } from './missions.mjs';
import { expedition } from './expedition.mjs';
import { createLibrary } from './yard-library.mjs';
import { createFleet } from './yard-fleet.mjs';
import { starter } from './yard-blueprint.mjs';
import { createFlight, restoreFlight, startEVA } from './yard-flight.mjs';
import { discoveries } from './mars-explorer-atlas.mjs';
import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { cityPlan } from './universe-city-plan.mjs';
import { roverPose } from './universe-rover.mjs';
import { createVoyage, createVoyageSession, createVoyageStore, helmIssue,
  restoreVoyage, SHIPYARD_FLIGHT } from './universe-voyage.mjs';
import { glassLakeVoyage } from './universe-voyage.test-helper.mjs';

const prefix='schu-space-simulator/', key=prefix+'universe', best=prefix+'v1/runway';
function device() {
  const files=new Map();
  const disk={
    files,writes:0,
    get length(){return files.size;},
    key:index=>[...files.keys()][index],
    getItem:id=>files.get(id)??null,
    setItem(id,value) { this.writes++; files.set(id,value); },
  };
  return Object.assign(disk,{storage:()=>disk,open:options=>createVoyageSession(()=>disk,options)});
}

test('adopt legacy campaigns, expedition, scores, atlas and fleet once without touching a draft',()=>{
  const d=device(), {storage}=d;
  const routes=[odyssey,marsJourney,europaJourney,titanJourney,titanExploration,proximaJourney];
  for (const open of routes) open(storage).start();
  expedition(storage).start();
  const ship=createFleet(storage).launch(starter());
  createLibrary(storage).saveDraft(starter('station'));
  d.setItem(best,'102');
  const previous=[...d.files];
  const s=d.open();
  assert.equal(s.voyage.here,'earth');
  assert.equal(s.store.saved,false);
  assert.deepEqual([...d.files],previous);
  s.update(v=>{v.operations.active={kind:'campaign',id:'mars',here:'earth',stage:'runway',elapsed:15.5};});
  const copy=d.open();
  for (const open of routes) assert.deepEqual(open(copy.storage).checkpoint,open(storage).checkpoint);
  assert.deepEqual(titanAtlas(copy.storage).survey,titanAtlas(storage).survey);
  assert.equal(expedition(copy.storage).run.chosen,'runway');
  assert.equal(pilotLog(copy.storage).best(MISSIONS[0]),102);
  assert.equal(createFleet(copy.storage).get(ship.id).name,ship.name);
  assert.equal(createLibrary(copy.storage).draft,null);
  assert.deepEqual(copy.voyage.operations.active,s.voyage.operations.active);
  assert.deepEqual([...d.files].slice(0,-1),previous);
  copy.storage().removeItem(prefix+'mars');
  assert.equal(marsJourney(d.open().storage).status,'new');
  assert.ok(copy.store.save(createVoyage(),{replace:true}));
  assert.deepEqual(d.open().voyage.operations,{records:{},active:null,progress:{}});
  assert.deepEqual([...d.files].slice(0,-1),previous);
});

test('one guarded write commits costs and records from existing game callbacks, or neither',()=>{
  const d=device(),store=createVoyageStore(d.storage);
  const s=d.open({store,initial:()=>createVoyage(starter(),'earth')});
  const costs=s.adapter((v,id,text,old)=>{
    const issue=helmIssue(v,'earth');
    if (issue) throw new Error(issue);
    if (text!==old) v.flight.batteryKWh/=2;
  });
  const route=odyssey(costs);
  const before=s.voyage;
  s.update((v,records)=>{
    v.operations.progress.odyssey={attempts:1,completed:0};
    route.start();
    records.setItem(best,'100');
    assert.ok(s.storage().getItem(prefix+'odyssey'));
  });
  assert.equal(d.writes,1);
  assert.equal(s.store,store);
  assert.ok(before.flight.batteryKWh>0);
  assert.equal(s.voyage.flight.batteryKWh,before.flight.batteryKWh/2);
  const next=restoreVoyage(store.voyage);
  next.here='mars';
  assert.ok(store.save(next));
  assert.throws(()=>s.update(()=>route.start()),/Earth/);
  assert.equal(d.writes,2);
  assert.deepEqual(d.open().voyage,store.voyage);
  assert.equal(d.files.size,1);
});

test('a broken record, oversized edit, quota or stale tab cannot replace a good checkpoint',()=>{
  const d=device(),a=d.open();
  a.storage().setItem(best,'99');
  const stale=d.open();
  a.storage().setItem(best,'88');
  assert.throws(()=>stale.storage().removeItem(best),/tab/);
  const before=a.voyage;
  for (const [id,value] of [[prefix+'mars','{"version":1,"status":"active","flight":{}}'],
    [best,'-1'],[best,' '.repeat(140000)+'1'],[prefix+'shipyard-library','{}'],
    ['__proto__','1'],['schu.exo-4294967296-b-explorer.settlements.v1','[]'],
    ['schu.earth-explorer.lap.constructor','1'],[key,'{}'],[SHIPYARD_FLIGHT,'{}']]) {
    assert.throws(()=>a.storage().setItem(id,value));
  }
  assert.throws(()=>a.update(v=>{v.operations.progress.mars={attempts:1,completed:2};}));
  assert.throws(()=>a.update(v=>{v.operations.active={kind:'mission',id:'unknown',here:'earth'};}));
  d.setItem=()=>{throw Error('Quota');};
  assert.throws(()=>a.update((v,r)=>{ v.flight.batteryKWh/=2; r.removeItem(best); }),/save/);
  assert.equal(a.voyage,before);
  assert.deepEqual(d.open().voyage,before);
  assert.equal(d.writes,2);
});

test('salvage other slots in a valid v1, lock unreadable voyages and stale imports',()=>{
  const d=device();
  const v=createVoyage();
  d.setItem(key,JSON.stringify(v));
  d.setItem(best,'27');
  const old=d.open();
  d.setItem(best,'26');
  assert.throws(()=>old.update(()=>{}),/tab/);
  assert.deepEqual(JSON.parse(d.getItem(key)),v);
  v.operations={active:{kind:'alien'},records:{[prefix+'shipyard-fleet']:'{',[best]:'21'}};
  d.setItem(key,JSON.stringify(v));
  const s=d.open();
  assert.equal(s.voyage.here,'saturn');
  assert.equal(s.voyage.operations.active,null);
  assert.deepEqual(s.voyage.operations.records,{[best]:'21'});
  d.setItem(key,'{"version":9}');
  const broken=d.open();
  assert.equal(broken.voyage,null);
  assert.throws(()=>broken.storage().setItem(best,'23'),/read/);
  assert.equal(d.getItem(key),'{"version":9}');
  const unavailable=createVoyageSession(()=>{throw Error('blocked');});
  assert.throws(()=>unavailable.update(()=>{}),/unavailable/);
});

test('legacy Glass Lake promotes a valid voyage, or parks only its rover beside existing progress',()=>{
  const d=device(),lake=glassLakeVoyage();
  lake.trip=roverPose(cityPlan(lake.genesis,'mars'));
  lake.greetings.mars={month:lake.genesis.month,pulses:3,pressure:.5};
  d.setItem(key+'/glass-lake',JSON.stringify(lake));
  assert.deepEqual(d.open().voyage.greetings,lake.greetings);
  assert.equal(d.open().voyage.operations.active.kind,'glass-lake');
  const custom=d.open({initial:()=>createVoyage(undefined,'earth')});
  assert.equal(custom.voyage.here,'earth');
  d.setItem(key,JSON.stringify(createVoyage()));
  const adopted=d.open();
  assert.equal(adopted.voyage.here,'saturn');
  assert.deepEqual(adopted.voyage.greetings,{});
  assert.deepEqual(adopted.voyage.trip,lake.trip);
  adopted.update(v=>{v.trip=null;});
  assert.equal(d.open().voyage.trip,null);
});

test('Mars migration fills missing journal and greeting slots without replacing the current colony',()=>{
  const d=device(),lake=glassLakeVoyage(), v=glassLakeVoyage();
  const month=v.genesis.month;
  const photo={month,range:1,pressure:0,thumb:'data:image/jpeg;base64,/9j/a',stage:'adult',behavior:'feeding',location:'Glass Lake'};
  const record={lineage:'mars-ray',name:'Prism ray',kind:'Ray',studied:false,photos:[photo]};
  lake.journal=[record];
  lake.greetings.mars={month,pulses:2,pressure:.2};
  v.genesis.colonies.mars.name='Preserved settlement';
  d.setItem(key+'/glass-lake',JSON.stringify(lake));
  d.setItem(key,JSON.stringify(v));
  const migrated=d.open().voyage;
  assert.deepEqual(migrated.greetings,lake.greetings);
  assert.deepEqual(migrated.journal,lake.journal);
  assert.deepEqual(migrated.genesis,v.genesis);
  v.journal=[{...record,name:'Existing name'}];
  v.greetings.mars={month,pulses:4,pressure:.5};
  d.setItem(key,JSON.stringify(v));
  const session=d.open();
  session.update(()=>{});
  assert.deepEqual(d.open().voyage.journal,v.journal);
  assert.deepEqual(d.open().voyage.greetings,v.greetings);
  assert.deepEqual(JSON.parse(d.getItem(key+'/glass-lake')),lake);
});

test('active Shipyard flight can park Earth departures and EVA in the regular save',()=>{
  const d=device(),s=d.open();
  for (const site of ['runway','pad','orbit']) {
    const f=createFlight(starter(),{site});
    if (site==='orbit') startEVA(f);
    s.update((v,records)=>{
      v.operations.active={kind:'shipyard',here:'earth',id:site};
      records.setItem(SHIPYARD_FLIGHT,JSON.stringify(f));
    });
    const copy=d.open();
    assert.deepEqual(restoreFlight(JSON.parse(copy.storage().getItem(SHIPYARD_FLIGHT))),restoreFlight(f));
    assert.deepEqual(copy.voyage.operations.active,s.voyage.operations.active);
  }
});

test('Explorer names, town, lap, landing and drive saves follow exact seeded world addresses',()=>{
  const d=device(),world=destination('exo-7-b'),base='schu.'+world.id+'-explorer.';
  discoveries(d.storage).rename(world,'Landing 7');
  const pose={up:[0,1,0],forward:[1,0,0]};
  const landing={site:world.sites[0],lander:pose,rover:{...pose,travel:0,odometer:0}};
  d.setItem(base+'expedition.v1',JSON.stringify(landing));
  d.setItem(base+'settlements.v1',JSON.stringify([{name:'High Point',lat:1,lon:2,heading:10,level:1}]));
  d.setItem(base+'lap.town-1,2','15.4');
  d.setItem(base+'motorway.frontier.v1',JSON.stringify({...landing,motorway:{s:1000,direction:-1}}));
  d.setItem(base+'journey.v1',JSON.stringify({...landing,clock:{seconds:0,solarSeconds:100,rate:1},
    journey:{index:0,path:['alpha','beta'],trip:{}}}));
  const previous=[...d.files];
  const s=d.open();
  s.update(v=>{v.operations.active={kind:'explorer',id:world.id,here:world.id,stage:'journey'};});
  const copy=d.open();
  assert.equal(discoveries(copy.storage).name(world),'Landing 7');
  for (const [id,text] of previous) assert.equal(copy.storage().getItem(id),text);
  copy.storage().removeItem(base+'expedition.v1');
  assert.equal(d.open().storage().getItem(base+'expedition.v1'),null);
});

test('an unindexed adapter reads a seeded legacy key once and never resurrects a removal',()=>{
  const d=device(),lap='schu.exo-4294967295-b-explorer.lap.town-4.1,-2.7';
  delete d.key;
  d.setItem(lap,'40.7');
  const s=d.open();
  assert.equal(s.storage().getItem(lap),'40.7');
  s.update((v,r)=>{
    r.removeItem(lap);
    assert.equal(r.getItem(lap),null);
  });
  assert.equal(d.open().storage().getItem(lap),null);
  assert.equal(d.getItem(lap),'40.7');
});

test('first checkpoint detects a new legacy world slot without blocking unrelated library edits',()=>{
  const d=device(),s=d.open(),lap='schu.exo-7-b-explorer.lap.town-4.1,-2.7';
  d.setItem(lap,'40.7');
  assert.throws(()=>s.storage().setItem(best,'91'),/tab/);
  assert.equal(d.getItem(key),null);
  const fresh=d.open();
  createLibrary(d.storage).saveDraft(starter());
  fresh.storage().setItem(best,'91');
  assert.equal(d.open().storage().getItem(lap),'40.7');
});

test('a partial read cannot silently retire inaccessible legacy saves',()=>{
  const d=device();
  d.setItem(key,JSON.stringify(createVoyage()));
  const get=d.getItem;
  d.getItem=id=>{
    if (id===best) throw Error('blocked');
    return get(id);
  };
  const s=d.open();
  assert.equal(s.voyage,null);
  assert.throws(()=>s.update(()=>{}),/read/);
  assert.equal(d.writes,1);
});

test('an over-limit migration cannot silently retire valid records',()=>{
  const d=device();
  for (let i=0;i<513;i++) d.setItem('schu.exo-'+Math.floor(i/24)+'-b-explorer.lap.town-'+i%24+',1','33');
  const s=d.open();
  assert.throws(()=>s.update(()=>{}),/limit/);
  assert.equal(d.getItem(key),null);
  assert.ok(s.store.save(createVoyage(),{replace:true}));
  assert.deepEqual(d.open().voyage.operations.records,{});
});
