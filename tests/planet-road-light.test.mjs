import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {HemisphereLight,PerspectiveCamera,Vector3} = await import("three");
const {lanes} = await import("vidgen/planet-motorway");
const {createMotorwayView} = await import("vidgen/planet-motorway-view");
hook.deregister();

test("night drives light standard meshes even when traffic is off",() => {
  const camera = new PerspectiveCamera(), sky = new HemisphereLight(0,0,0);
  sky.position.set(1,0,0);
  const air = {light:{sky},sun:new Vector3(-1,0,0)};
  const roads = createMotorwayView({lanes,length:0,seed:1},{air});
  roads.update(camera);
  assert.equal(sky.intensity,0);
  roads.update(camera,{driving:true});
  const night = sky.intensity;
  assert.ok(night > 1 && sky.color.b > sky.color.r && sky.color.r > sky.groundColor.r && sky.groundColor.r > 0);
  roads.update(camera,{driving:true});
  assert.equal(sky.intensity,night);

  sky.intensity = 0;
  air.sun.set(0,1,0);
  roads.update(camera,{driving:true});
  assert.ok(sky.intensity > 0 && sky.intensity < night);

  sky.intensity = .2;
  sky.color.set(0xffedce);
  air.sun.set(1,0,0);
  roads.update(camera,{driving:true});
  assert.equal(sky.intensity,.2);
  assert.equal(sky.color.getHex(),0xffedce);
  roads.dispose();
});
