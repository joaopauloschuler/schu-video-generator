import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, newBlueprint, starter } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';
import { analyze, createFlight, stepFlight } from './yard-flight.mjs';
import { bounds, frameCamera } from './yard-spatial.mjs';
import { createTurnGuide } from './yard-turn-guide.mjs';
import { torqueLegend } from './yard-ui.mjs';

const add = (bp,type,at,rotation) => edit(bp,{op:'add',type,at,rotation});

test('the tug arrow follows the nose through opposite previews, section moves and undo', () => {
  const draft = createDraft({ draft:starter(), list:[], saveDraft() {} });
  const guide = createTurnGuide(), { group } = guide;
  draft.start('truss');
  for (const sign of [1,-1]) {
    const { report } = draft.preview([0,sign,0]);
    guide.setTurn(report,12);
    assert.ok(group.visible && group.position.equals(new Vector3(...report.com)));
    assert.ok(new Vector3(0,0,1).applyQuaternion(group.quaternion).x*sign > .999);
    assert.ok(new Vector3(0,1,0).applyQuaternion(group.quaternion).y*sign > .999);
    assert.match(torqueLegend(report),sign > 0 ? /Nose up \(\+X\)/ : /Nose down \(−X\)/);
  }
  draft.place([0,1,0]);
  draft.moveSection();
  draft.liftSection();
  const moved = draft.preview([0,-1,0]).report;
  assert.ok(moved.turnAxis[0]<0 && draft.report.turnAxis[0]>0);
  draft.place([0,-1,0]);
  assert.deepEqual(draft.report.turnAxis,moved.turnAxis);
  draft.change({ op:'undo' });
  assert.ok(draft.report.turnAxis[0]>0);
  draft.change({ op:'undo' });
  guide.setTurn(draft.report,12);
  assert.equal(group.visible,false);
  assert.match(torqueLegend(draft.report),/Balanced/);
  assert.match(torqueLegend(analyze(newBlueprint())),/No main thrust/);
});

test('opposing drives turn without net thrust and reversing both reverses the arrow', () => {
  const base = add(newBlueprint(),'tank',[0,0,1]);
  for (const [rotation,opposite,label] of [
    [[0,0,0],[0,180,0],'Yaw left (+Y)'], [[0,180,0],[0,0,0],'Yaw right (−Y)'],
    [[90,0,0],[270,0,0],'Bank left (+Z)'], [[270,0,0],[90,0,0],'Bank right (−Z)'],
  ]) {
    const bp = add(add(base,'chemical',[1,0,0],rotation),'chemical',[-1,0,0],opposite);
    const report = analyze(bp);
    assert.equal(report.thrustN,0);
    assert.equal(torqueLegend(report),'Torque 880 kN·m · '+label);
  }
});

test('the predicted axis matches the first unassisted burn with coupled inertia', () => {
  const bp = add(add(starter(),'truss',[0,1,0]),'tank',[1,1,0]);
  const report = analyze(bp), flight = createFlight(bp);
  assert.equal(report.torqueNm[2],0);
  assert.ok(Math.abs(report.turnAxis[2])>1e-3);
  stepFlight(flight,{ throttle:1, assist:false });
  const actual = new Vector3(...flight.omega).normalize();
  assert.ok(actual.distanceTo(new Vector3(...report.turnAxis))<1e-8);
});

test('the rotation guide fits below the legend on a phone and a wide canvas', () => {
  const guide = createTurnGuide(), point = new Vector3();
  const bp = add(starter(),'truss',[0,-1,0]);
  const box = bounds(bp), hull = bp.parts.map(part => bounds({parts:[part]}));
  guide.setTurn(analyze(bp),box.getSize(point).length());
  // Short bays put the two-line legend in its own 35 px row above the canvas.
  for (const [width,height,legendBottom] of [
    [320,120-35,0], [360,180-35,0], [375,236,44], [395,260,44], [430,277,44], [817,601,44],
  ]) {
    const camera = new PerspectiveCamera(36,width/height,.04,2500);
    frameCamera(camera,point,box,undefined,hull);
    guide.fit(camera,width,height);
    guide.group.updateMatrixWorld();
    let top = height, bottom = 0;
    for (const mesh of guide.group.children) {
      const positions = mesh.geometry.attributes.position;
      for (let i=0;i<positions.count;i++) {
        point.fromBufferAttribute(positions,i).applyMatrix4(mesh.matrixWorld).project(camera);
        const y = (1-point.y)*height/2;
        top = Math.min(top,y);
        bottom = Math.max(bottom,y);
      }
    }
    assert.ok(top>legendBottom && bottom<height && bottom-top>height*.2);
  }
});
