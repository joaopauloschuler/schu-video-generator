import * as THREE from 'three';
import { flicker } from 'vidgen/space-craft';
import { CATALOG, links, stats } from './yard-blueprint.mjs';
import { centrelineX, placeBlock } from './yard-spatial.mjs';
import { partsKit } from './yard-parts.mjs';
import { surfaceMotion } from './yard-sailplane.mjs';
import { rotorMotion } from './yard-rotor.mjs';
import { SUN_DIRECTION } from './yard-solar.mjs';
import { canInspect } from './yard-rooms.mjs';

let shared, users = 0;
const axis = new THREE.Vector3(0,0,1);

function brackets() {
  const segments = [];
  for (const x of [-1,1]) for (const y of [-1,1]) for (const z of [-1,1]) {
    for (let i=0;i<3;i++) {
      const tip = [x,y,z];
      tip[i] *= .56;
      segments.push(x,y,z,...tip);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(segments,3));
  const marker = new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({
    color:0xffbc48, transparent:true, depthTest:false, depthWrite:false, toneMapped:false,
  }));
  marker.visible = false;
  marker.renderOrder = 8;
  return marker;
}

function deployment() {
  const canopy = new THREE.Group();
  const cloth = new THREE.SphereGeometry(1,24,8,0,Math.PI*2,.1,1.34);
  cloth.scale(3,1.45,3).translate(0,5,0);
  const colors = [];
  for (let i=0;i<cloth.attributes.position.count;i++) {
    colors.push(...new THREE.Color(i%25%4 < 2 ? 0xef6723 : 0xf5e8d5).toArray());
  }
  cloth.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
  canopy.add(new THREE.Mesh(cloth,new THREE.MeshStandardMaterial({side:THREE.DoubleSide,vertexColors:true})));
  const line = [];
  for (let i=0;i<12;i++) {
    const angle = Math.PI*i/6;
    line.push(0,0,0,2.97*Math.sin(angle),5.19,2.97*Math.cos(angle));
  }
  const cords = new THREE.BufferGeometry();
  cords.setAttribute('position',new THREE.Float32BufferAttribute(line,3));
  canopy.add(new THREE.LineSegments(cords,new THREE.LineBasicMaterial({color:0xffdab3})));
  return canopy;
}

function attachment(kit, a, b) {
  const direction = b.position.clone().sub(a.position).normalize();
  // Broad pressure tunnels join axial modules. Across arrays and beneath
  // accessories use narrower exposed spars.
  const axial = group => Math.abs(direction.dot(axis.clone().applyQuaternion(group.quaternion))) > .99;
  const thin = [a,b].some(node => CATALOG[node.name].pressure ||
    ['solar','solarThermal','radiator','sail','wing','fin','gear','rcs','contra','reactionWheel','cmg'].includes(node.name));
  const link = kit.get(thin ? 'spar' : axial(a) && axial(b) ? 'joint' : 'brace').clone();
  const radius = Math.min(a.scale.x,b.scale.x);
  // End the spar at the wheel housing so it clears the spinning hardware.
  const inset = node => CATALOG[node.name].gyroNm ?
    node.scale.x * (node.name==='reactionWheel' && axial(node) ? .24 : .73) : 0;
  const start = inset(a), end = inset(b);
  link.position.lerpVectors(a.position,b.position,.5).addScaledVector(direction,(start-end)/2);
  link.quaternion.setFromUnitVectors(axis,direction);
  link.scale.set(radius,radius,1-(start+end)/2);
  return link;
}

function instrument(part, group, kit) {
  const spec = stats(part);
  const jets = [], glow = [], originals = new Map();
  const wreck = kit.get('wreck');
  let status = 1, debris, chute, heatLight;
  const shell = group.children[0];
  const surfaces = spec.group==='Sailplane' || spec.pressure ? surfaceMotion(shell) : null;
  const rotor = part.type==='contra' ? rotorMotion(shell) : null;
  const wheel = spec.gyroNm && shell.getObjectByName('flywheel');
  const cradle = wheel && shell.getObjectByName('cradle');
  let wheelTime;
  const blanket = spec.solarM2 && shell.getObjectByName('blanket');
  const pivot = blanket || (spec.solarM2 && shell.getObjectByName('gimbal'));
  let panelTime;
  shell.traverse(mesh => {
    if (!mesh.isMesh || (rotor && mesh.material.isMeshBasicMaterial)) return;
    if ((spec.thermalKW || part.type==='thermalBattery') && mesh.material.isMeshBasicMaterial) {
      heatLight ??= mesh.material.clone();
      mesh.material = heatLight;
    } else if (mesh.userData.plume) {
      mesh.material = mesh.material.clone();
      const exhaust = new THREE.Vector3(0,-1,0).applyQuaternion(mesh.quaternion)
        .applyQuaternion(mesh.parent.quaternion).applyQuaternion(group.quaternion);
      jets.push({mesh,exhaust});
    } else if (mesh.material.name==='glow') {
      mesh.material = mesh.material.clone();
      glow.push(mesh);
    } else originals.set(mesh,mesh.material);
  });
  return {
    part, group, spec,
    update(f, damageSkin, fraction, force, controls) {
      const health = f.health[part.id];
      const now = !health ? 0 : health < .999 ? .5 : 1;
      if (now !== status) {
        status = now;
        if (!status && !debris) {
          debris = wreck.clone();
          group.add(debris);
        }
        if (debris) debris.visible = !status;
        shell.visible = !!status;
        for (const [mesh,skin] of originals) mesh.material = status===.5 ? damageSkin : skin;
      }
      surfaces?.(f.readings?.glider ?? controls,f.sweep);
      if (rotor) {
        const c = f.readings?.contra;
        rotor.update(f.elapsed,c?.intakeKW ? health * c.heatDrawKW / c.intakeKW : 0);
      }
      if (wheel) {
        // Limit apparent speed in time warp and freeze on pause or power loss.
        const dt = THREE.MathUtils.clamp(f.elapsed-(wheelTime ?? f.elapsed),0,.1);
        wheelTime = f.elapsed;
        const power = health * (f.readings?.allocation?.systems ?? 0);
        const load = f.readings?.wheelDuty ?? 0;
        wheel.rotation.z += dt * power * (cradle ? 8 : 3+6*load);
        if (cradle) cradle.rotation.x += (.69+.63*load-cradle.rotation.x)*dt*power*8;
      }
      if (heatLight && spec.thermalKWh) {
        const stored = f.thermalKWh?.[part.id] ?? 0;
        heatLight.color.setScalar(.05 + 1.4 * stored / spec.thermalKWh);
      } else if (heatLight) {
        const level = f.thermalReactor?.status==='running' ? f.thermalReactor.level * health : 0;
        heatLight.color.setScalar(.035 + level * (1.2 + .08*Math.sin(f.elapsed*3)));
      }
      if (pivot) {
        const mode = f.sun?.mode ?? 'tracking';
        if (mode==='tracking') {
          const local = new THREE.Quaternion(...f.quaternion).multiply(group.quaternion).invert();
          const sun = SUN_DIRECTION.clone().applyQuaternion(local);
          sun.x *= shell.scale.x;
          pivot.quaternion.setFromUnitVectors(pivot.up,sun);
        } else pivot.quaternion.identity();
        if (blanket) {
          // Wind the absorber into the trailing edge. Replays may seek backwards.
          const target = mode==='stowed' ? 0 : 1;
          const step = panelTime==null || f.elapsed<panelTime ? 1 : (f.elapsed-panelTime)*1.4;
          panelTime = f.elapsed;
          blanket.scale.z += THREE.MathUtils.clamp(target-blanket.scale.z,-step,step);
          blanket.visible = blanket.scale.z>0;
        } else for (const leaf of pivot.children) {
          if (leaf.name==='bank') leaf.rotation.z = mode==='stowed' ? -leaf.scale.x*Math.PI/2 : 0;
        }
      }
      if (part.type==='parachute') {
        if (f.chute && !chute) {
          chute = deployment();
          group.add(chute);
        }
        if (chute) chute.visible = f.chute && !!health;
      }
      for (const {mesh,exhaust} of jets) {
        const duty = fraction * health * (spec.rcsN ? Math.max(0,-force.dot(exhaust)) : 1);
        const intensity = flicker(f.elapsed) * duty;
        mesh.visible = duty > .00001;
        const now = mesh.material.uniforms.uNow.value;
        now.x = intensity;
        now.y = f.elapsed;
        for (const inner of glow) {
          inner.material.color.fromArray(mesh.userData.plume.color).multiplyScalar(3.2*intensity).addScalar(.016);
        }
      }
    },
    release() {
      rotor?.release();
      heatLight?.dispose();
      for (const {mesh} of jets) mesh.material.dispose();
      for (const mesh of glow) mesh.material.dispose();
      chute?.traverse(node => {
        node.geometry?.dispose();
        node.material?.dispose();
      });
    },
  };
}

/** Reusable editor and flight object. The local origin is the blueprint grid origin. */
export function createShip(initial) {
  const kit = shared ??= partsKit();
  users++;
  const object = new THREE.Group(), structure = new THREE.Group(), inspection = new THREE.Group();
  const parts = new Map(), state = new Map(), marker = brackets();
  const light = new THREE.PointLight(0x79f2ff, .52, 2.6);
  const damaged = new THREE.MeshStandardMaterial({color:0x9c361d,emissive:0x3f0900,roughness:.86,vertexColors:true});
  object.add(structure,inspection,marker,light);
  let blueprint, centreline, selected, demo, gearDown = false;

  function select(id) {
    selected = id;
    const group = parts.get(id);
    marker.visible = !!group && structure.visible;
    if (!group) return;
    marker.position.copy(group.position);
    marker.scale.setScalar(.882*group.scale.x);
  }

  function inspect(id) {
    const entry = state.get(id);
    demo?.release();
    demo = null;
    inspection.clear();
    structure.visible = !entry;
    if (entry) {
      const part = entry.part;
      // Expose the machinery only in isolation. The flight mesh is a sealed skin.
      const section = kit.get(entry.spec.intakeKW ? 'contra' : part.type,canInspect(part.type)).clone();
      section.position.copy(entry.group.position);
      section.scale.copy(entry.group.scale);
      if (entry.spec.pressure) section.quaternion.copy(entry.group.quaternion);
      if (!entry.spec.intakeKW) fitPanel(section, part);
      inspection.add(section);
      if (entry.spec.intakeKW) demo = rotorMotion(section);
      light.position.copy(section.position).add(new THREE.Vector3(0,.48,.42).multiplyScalar(part.scale));
    } else {
      const root = parts.get(blueprint.root);
      light.position.copy(root.position).add(new THREE.Vector3(0,.98,-.4));
    }
    select(selected);
    return demo;
  }

  function fitPanel(shell, part) {
    const spec = CATALOG[part.type];
    if (spec.group !== 'Sailplane' && !spec.pressure) return;
    shell.scale.x = Math.abs(shell.scale.x) * (part.side ?? (part.at[0] < centreline ? -1 : 1));
  }

  function setBlueprint(bp, deployGear = false) {
    blueprint = bp;
    centreline = centrelineX(bp);
    structure.clear();
    parts.clear();
    const previous = new Map(state);
    state.clear();
    for (const part of bp.parts) {
      let entry = previous.get(part.id);
      if (entry?.part === part && (part.type!=='gear' || deployGear===gearDown)) previous.delete(part.id);
      else {
        const group = placeBlock(new THREE.Group(),part);
        group.name = part.type;
        group.userData.partId = part.id;
        group.add(kit.get(deployGear && part.type==='gear' ? 'gear-down' : part.type).clone());
        entry = instrument(part,group,kit);
      }
      fitPanel(entry.group.children[0],part);
      parts.set(part.id,entry.group);
      state.set(part.id,entry);
      structure.add(entry.group);
    }
    gearDown = deployGear;
    for (const item of previous.values()) item.release();
    for (const [a,b] of links(bp)) {
      if (CATALOG[a.type].group === 'Sailplane' && CATALOG[b.type].group === 'Sailplane') continue;
      structure.add(attachment(kit,parts.get(a.id),parts.get(b.id)));
    }
    inspect(null);
  }
  setBlueprint(initial);

  const force = new THREE.Vector3(), inverse = new THREE.Quaternion();
  const available = new Set();
  function update(f, controls = {}) {
    const deployGear = f.environment==='air';
    if (blueprint!==f.blueprint || gearDown!==deployGear) setBlueprint(f.blueprint,deployGear);
    object.position.fromArray(f.position);
    object.quaternion.fromArray(f.quaternion);
    if (controls.brake) force.fromArray(f.velocity).applyQuaternion(inverse.copy(object.quaternion).invert()).negate();
    else force.set(controls.right??0,controls.up??0,-(controls.forward??0));
    force.normalize();
    available.clear();
    let thrust = 0, rcs = 0;
    for (const {spec,part} of state.values()) {
      if (f.health[part.id] && f.fuelKg[part.id]>0) available.add(spec.fuel);
    }
    const ready = spec => available.has(spec.fuel) && (!spec.airOnly || f.environment==='air');
    for (const {spec,part} of state.values()) {
      if (!ready(spec)) continue;
      thrust += spec.thrustN*f.health[part.id];
      rcs += spec.rcsN*f.health[part.id];
    }
    const burn = thrust ? (f.readings?.thrustN??0)/thrust : 0;
    const puff = rcs ? (f.readings?.rcsN??0)/rcs : 0;
    for (const item of state.values()) {
      item.update(f,damaged,ready(item.spec) ? item.spec.rcsN ? puff : burn : 0,force,controls);
    }
    light.intensity = f.health[blueprint.root] * (.52+.08*Math.sin(f.elapsed*3));
  }

  return { object, parts, update, select, setBlueprint, inspect, marker, fitPanel,
    preview(type) { return kit.get(type).clone(); },
    dispose() {
      object.removeFromParent();
      demo?.release();
      for (const item of state.values()) item.release();
      marker.geometry.dispose();
      marker.material.dispose();
      damaged.dispose();
      if (!--users) {
        kit.dispose();
        shared = null;
      }
    },
  };
}
