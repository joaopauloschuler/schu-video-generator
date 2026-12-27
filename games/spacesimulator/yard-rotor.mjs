import * as THREE from 'three';

const ice = 0x75fff9, ceramic = 0xe6f2f9, enamel = 0x166078, copper = 0xee8438;
const rim = 0x7495ae, core = 0x122338;

// Tapered light above and below the race. One transparent draw per device.
function frost() {
  const shell = new THREE.CylinderGeometry(.79,.79,.96,64,18, true);
  const p = shell.attributes.position, colors = [];
  for (let i=0; i<p.count; i++) {
    const y = Math.abs(p.getY(i)) / .48;
    const a = Math.atan2(p.getX(i),p.getZ(i));
    const streak = (.5 + .5*Math.cos(11*a+4*y)) ** 4;
    const glow = Math.sin(Math.PI*y) * (.38 + .62*streak);
    const r = 1 - .23*y*y;
    p.setXYZ(i,p.getX(i)*r,p.getY(i),p.getZ(i)*r);
    colors.push(.09*glow,.78*glow,glow);
  }
  shell.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
  shell.rotateX(Math.PI/2);
  const material = new THREE.MeshBasicMaterial({
    vertexColors:true, blending:THREE.AdditiveBlending, transparent:true,
    depthWrite:false, opacity:.28, toneMapped:false, side:THREE.DoubleSide,
  });
  const mist = new THREE.Mesh(shell,material);
  mist.name = 'frost';
  return mist;
}

/** Axial construction on +Z. The kit turns the assembly upright at the mount. */
export function rotor(base, track, drum, around) {
  base.disk(core,.64,-.28,.02,.765,24);
  base.disk(enamel,.75,-.18,-.05,.77,24);
  base.disk(rim,.49,-.35,-.26,.65,24);
  base.disk(core,.37,-.4,-.35,.47,16);
  base.ring(ice,.355,-.4,.028);
  base.ring(copper,.745,-.185,.027);
  base.ring(ice,.76,-.033,.027);
  base.ring(rim,.726,.026,.069);
  base.ring(core,.72,.067,.055);
  base.ring(ice,.686,.113,.019);
  around(12,(a,x,y,i) => {
    const at = (r,z) => [r*x,r*y,z];
    base.box(i%3 ? ceramic : copper,[.105,.26,.16],at(.731,.075),[0,0,a]);
    base.box(core,[.054,.158,.018],at(.731,.161),[0,0,a]);
    base.box(ice,[.022,.118,.023],at(.731,.164),[0,0,a]);
    base.box(rim,[.068,.17,.16],at(.684,-.218),[0,-.57,a,'ZYX']);
  });

  track.ring(rim,.551,.078,.063);
  around(10,(a,x,y,i) => {
    const at = z => [.548*x,.548*y,z];
    for (const [color,r,z,height] of [
      [copper,.108,.177,.197], [ice,.115,.219,.048], [core,.118,.309,.09],
      [i%2 ? copper : ceramic,.108,.363,.058], [core,.072,.394,.026], [ice,.036,.41,.021],
    ]) {
      track.add(color,new THREE.CylinderGeometry(r,r,height,16),at(z),[Math.PI/2,0,0]);
    }
  });
  track.ring(ice,.548,.301,.016);
  track.ring(copper,.548,.083,.021);

  drum.disk(core,.419,.006,.32);
  drum.disk(enamel,.425,.128,.319);
  drum.ring(ice,.404,.344,.025);
  drum.disk(rim,.37,.342,.39,.32,20);
  drum.disk(core,.311,.39,.412,.28);
  drum.ring(copper,.282,.419,.014);
  drum.ring(ice,.217,.418,.026);
  drum.add('glass',new THREE.SphereGeometry(.18,24,12).scale(1,1,.64),[0,0,.411]);
  drum.ring(ice,.11,.499,.012);
  around(9,(a,x,y) => {
    drum.box(ceramic,[.088,.146,.065],[.337*x,.337*y,.386],[0,.37,a,'ZYX']);
    drum.box(copper,[.05,.132,.148],[.414*x,.414*y,.219],[0,0,a]);
  });
  const assembly = base.finish('stator');
  assembly.add(track.finish('rollers'),drum.finish('inductor'),frost());
  return assembly;
}

/** Bind independent light and frost levels to a cloned block, sharing its geometry. */
export function rotorMotion(shell) {
  const rollers = shell.getObjectByName('rollers');
  const drum = shell.getObjectByName('inductor');
  const mist = shell.getObjectByName('frost');
  const light = new THREE.MeshBasicMaterial({vertexColors:true, toneMapped:false});
  mist.material = mist.material.clone();
  shell.traverse(mesh => {
    if (mesh !== mist && mesh.material?.isMeshBasicMaterial) mesh.material = light;
  });
  return {
    update(seconds, power) {
      const angle = power ? seconds : 0;
      rollers.rotation.z = 1.16*angle;
      drum.rotation.z = -1.8*angle;
      mist.rotation.z = -.61*angle;
      mist.visible = !!power;
      mist.material.opacity = power * (.57 + .06*Math.sin(angle*4));
      light.color.setScalar(.026 + 1.48*power);
    },
    release() {
      light.dispose();
      mist.material.dispose();
    },
  };
}
