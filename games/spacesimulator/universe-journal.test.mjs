import test from 'node:test';
import assert from 'node:assert/strict';
import { BoxGeometry, Mesh, MeshBasicMaterial, PerspectiveCamera, Scene, Sprite, SpriteMaterial, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { newBlueprint } from './yard-blueprint.mjs';
import { createVoyage, createVoyageStore, performVoyage, restoreVoyage } from './universe-voyage.mjs';
import { MAX_ADVANCE, MAX_MONTH } from './universe-genesis.mjs';
import { comparison, discovery, evolution, traits, THUMB_LIMIT } from './universe-journal.mjs';
import { LINEAGE, PLUMES, plumeBearing } from './universe-cloud-flight.mjs';
import { skyGrazers } from './universe-grazers.mjs';
import { scan } from './universe-survey.mjs';

const thumb='data:image/jpeg;base64,/9j/AA==';
const shot=(v,override={},lineage=LINEAGE)=>performVoyage(v,{
  op:'sighting',lineage,kind:'Sky grazer',
  photo:{location:'Saturn · Storm belt',pressure:0,range:22,stage:'adult',behavior:'Feeding',thumb,...override},
});
const leap=(v,months=MAX_ADVANCE)=>performVoyage(v,{op:'genesis',command:{op:'advance',months}});

test('frame rejects distant, hidden, obstructed, off-axis and behind-camera subjects',()=>{
  const camera=new PerspectiveCamera(60,1,.1,1000);
  const target={position:new Vector3(0,0,-20),radius:2};
  const scene={camera,subjects:[target]};
  assert.equal(scan(scene).range,20);
  for (const coords of [[0,0,20],[0,0,-45],[0,0,-1],[12,0,-20]]) {
    target.position.set(...coords);
    assert.ok(scan(scene).reason);
  }
  target.position.set(0,0,-20);
  const cliff=new Mesh(new BoxGeometry(3,3,3),new MeshBasicMaterial());
  cliff.position.z=-7;
  cliff.updateMatrixWorld();
  scene.obstacles=[cliff];
  assert.equal(scan(scene).reason,'View blocked');
  cliff.visible=false;
  assert.equal(scan(scene).reason,'');
  target.object=cliff;
  assert.ok(scan(scene).reason);
});

test('an ROV lamp halo can cross the target without eclipsing it, while the hull blocks the shutter',()=>{
  const camera=new PerspectiveCamera(),hull=new Mesh(new BoxGeometry(),new MeshBasicMaterial());
  const glow=new Sprite(new SpriteMaterial({depthWrite:false}));
  hull.add(glow);
  const subjects=[{position:new Vector3(0,0,-8),radius:1}];
  const frame={camera,subjects,obstacles:[hull]};
  hull.position.set(2,0,-4);
  glow.position.set(-2,0,0);
  hull.updateMatrixWorld();
  assert.equal(scan(frame).reason,'');
  hull.position.x=0;
  hull.updateMatrixWorld();
  assert.equal(scan(frame).reason,'View blocked');
});

test('the capsule bridge can name and study contrasting views, and the plume bearing follows the pilot',()=>{
  const v=createVoyage(newBlueprint());
  const analyze=()=>performVoyage(v,{op:'study',lineage:LINEAGE,a:0,b:1});
  shot(v);
  shot(v);
  assert.throws(analyze);
  v.journal[0].studied=true;
  assert.throws(()=>restoreVoyage(v));
  v.journal[0].studied=false;
  shot(v,{stage:'calf'});
  for (let i=0;i<7;i++) shot(v);
  const entry=discovery(v,LINEAGE);
  assert.equal(entry.photos.length,5);
  assert.equal(entry.photos[1].stage,'calf');
  analyze();
  const rename=name=>performVoyage(v,{op:'species',lineage:LINEAGE,name});
  assert.throws(()=>rename('<img>'));
  rename(' Aurelia ');
  const saved=restoreVoyage(JSON.parse(JSON.stringify(v)));
  assert.equal(saved.journal[0].name,'Aurelia');
  assert.ok(saved.journal[0].studied);
  const s={...PLUMES[0],yaw:0};
  s.z+=7;
  assert.equal(plumeBearing(s).range,7);
  s.yaw=Math.PI/2;
  assert.ok(plumeBearing(s).turn<0);
});

test('a later discovery cannot take a name already assigned to another lineage',()=>{
  const v=createVoyage();
  shot(v);
  performVoyage(v,{op:'species',lineage:LINEAGE,name:'SKY GRAZER'});
  shot(v,{},'another-grazer');
  assert.equal(v.journal[0].name,'Sky grazer 2');
  assert.equal(v.journal[0].kind,'Sky grazer');
  assert.throws(()=>performVoyage(v,{op:'species',lineage:LINEAGE,name:'Sky grazer 2'}));
  assert.deepEqual(restoreVoyage(v).journal,v.journal);
});

test('Genesis centuries change the live mesh and retained photos, with deterministic habitat effects',()=>{
  const v=createVoyage();
  shot(v);
  const entry=v.journal[0], first=entry.photos[0], initial=traits(entry,first);
  assert.notDeepEqual(evolution('glow-fern',0),initial);
  const [grazer]=skyGrazers(new Scene(),[{size:1,young:false}]);
  grazer.evolve(initial);
  const u=grazer.object.material.uniforms;
  const original=u.crest.value.getHex();
  leap(v);
  shot(v);
  const pair=comparison(entry,first,entry.photos[1]);
  assert.equal(pair.months,6000);
  assert.ok(pair.changes.includes('pigment'));
  grazer.evolve(pair.last);
  assert.notEqual(u.crest.value.getHex(),original);
  assert.equal(u.bands.value,pair.last.bands);
  leap(v);
  assert.notDeepEqual(evolution(LINEAGE,12000),pair.last);
  assert.notDeepEqual(evolution(LINEAGE,12000,1),evolution(LINEAGE,12000,-1));
  assert.deepEqual(traits(entry,first),initial);
  assert.deepEqual(restoreVoyage(v).journal,v.journal);
  assert.throws(()=>leap(v,MAX_ADVANCE+1));
  v.genesis.month=MAX_MONTH;
  assert.throws(()=>leap(v,1));
});

test('legacy voyages, capped local saves, thumbnail input and future dates',()=>{
  const v=createVoyage();
  delete v.journal;
  v.journal=restoreVoyage(v).journal;
  assert.deepEqual(v.journal,[]);
  for (const bad of ['https://example.org','data:image/svg+xml;base64,/9j/AA==',thumb.repeat(500)]) {
    assert.throws(()=>shot(v,{thumb:bad}));
  }
  const full=thumb.slice(0,-2).padEnd(THUMB_LIMIT,'A');
  for (let i=0;i<16;i++) for (let j=0;j<5;j++) shot(v,{thumb:full},'grazer-'+i);
  assert.throws(()=>shot(v));
  let data=null;
  const storage=()=>({getItem:()=>data,setItem:(_,text)=>data=text});
  assert.ok(createVoyageStore(storage).save(v));
  assert.ok(data.length<2*1024*1024);
  assert.equal(createVoyageStore(storage).voyage.journal.length,16);
  v.journal[0].photos[0].month=5;
  assert.throws(()=>restoreVoyage(v));
});
