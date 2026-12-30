import test from 'node:test';
import assert from 'node:assert/strict';
import { Group, PerspectiveCamera, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, newBlueprint, orient, PITCH, SCALES, sockets, starter } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';
import { bounds, frameCamera, placeBlock, sectionBounds } from './yard-spatial.mjs';

test('block transforms agree with the editor on every quarter turn, size and thrust axis', () => {
  const block = new Group(), angles = [0,90,180,270];
  for (const x of angles) for (const y of angles) for (const z of angles) {
    for (const scale of SCALES) {
      const part = {at:[-1,2,5],rotation:[x,y,z],scale};
      placeBlock(block,part);
      const centre = new Vector3(...part.at).multiplyScalar(PITCH);
      assert.deepEqual(block.position,centre);
      for (const direction of [[1,0,0],[0,1,0],[0,0,-1]]) {
        const expected = new Vector3(...orient(part,direction)).multiplyScalar(scale).add(centre);
        assert.ok(block.localToWorld(new Vector3(...direction)).distanceTo(expected) < 1e-10);
      }
    }
  }
});

test('the hull envelope follows each size without expanding the grid spacing', () => {
  const box = bounds({parts:[{at:[-1,2,3],scale:.5},{at:[1,2,3],scale:1.25}]});
  assert.deepEqual(box.min.toArray(),[-2.4,3,5]);
  assert.deepEqual(box.max.toArray(),[3,5,7]);
});

test('one camera fit contains a long rotated section at its original pivot and every socket', () => {
  let ship = newBlueprint();
  for (let x=1;x<=8;x++) ship = edit(ship,{op:'add',type:'truss',at:[x,0,0]});
  const draft = createDraft({draft:ship,list:[],saveDraft() {}});
  draft.select('p2');
  draft.moveSection();
  draft.liftSection();
  draft.change({op:'rotate',axis:'z'});
  const { pivot,sockets,remainder } = draft.section;
  const camera = new PerspectiveCamera(36,1.5,.04,2500);
  const box = bounds(remainder);
  frameCamera(camera,new Vector3(),box,undefined,[box,...sectionBounds(draft.section)]);
  for (const {at} of [pivot,...sockets]) {
    for (const part of draft.preview(at).part) {
      const point = new Vector3(...part.at).multiplyScalar(PITCH).project(camera);
      assert.ok(Math.abs(point.x)<1 && Math.abs(point.y)<1 && Math.abs(point.z)<1);
    }
  }
});

test('fitting asymmetric hulls and open sockets leaves a border in portrait and landscape', () => {
  for (const design of ['tug','carrier','station','explorer']) {
    const bp = starter(design);
    const hull = bp.parts.map(part => bounds({parts:[part]}));
    for (const {at} of sockets(bp)) hull.push(bounds({parts:[{at,scale:.48}]}));
    for (const aspect of [.52,1.5,2.66]) {
      const camera = new PerspectiveCamera(36,aspect,.04,2500);
      const target = new Vector3();
      frameCamera(camera,target,bounds(bp),undefined,hull);
      let coverage = 0;
      for (const shape of hull) {
        for (const x of [shape.min.x,shape.max.x]) for (const y of [shape.min.y,shape.max.y]) {
          for (const z of [shape.min.z,shape.max.z]) {
            const p = new Vector3(x,y,z).project(camera);
            assert.ok(Math.abs(p.z) < 1);
            coverage = Math.max(coverage,Math.abs(p.x),Math.abs(p.y));
          }
        }
      }
      assert.ok(Math.abs(coverage-.86) < 1e-9);
    }
  }
});
