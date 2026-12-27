/* Blend the full local-space GLB pose before skinning. Three r128's shader
 * selects only eight targets and can consume only four with morph normals. */
'use strict';
// Derivatives are scaled to this PTS interval. A manual gain can clip a
// target, so constrain the result to both endpoints as well as rig limits.
function facekeyHermite(a, [target, m0, m1], t, low, high) {
  const b = Math.min(high, Math.max(low, target));
  const value = a + (b-a)*t*t*(3-2*t) + t*(1-t)*((1-t)*m0 - t*m1);
  return Math.min(Math.max(a,b), Math.max(Math.min(a,b), value));
}

function facekeyMixer(mesh) {
  const source = mesh.geometry;
  const weights = mesh.morphTargetInfluences;
  // A GLB can instance geometry. Only the animated buffers must be private.
  const geometry = new THREE.BufferGeometry();
  if (!source.boundingBox) source.computeBoundingBox();
  geometry.boundingBox = source.boundingBox.clone();
  geometry.setIndex(source.index);
  for (const [key, value] of Object.entries(source.attributes)) geometry.setAttribute(key, value);
  for (const group of source.groups) geometry.addGroup(group.start, group.count, group.materialIndex);
  geometry.setDrawRange(source.drawRange.start, source.drawRange.count);

  function components(attribute) {
    if (!attribute.isInterleavedBufferAttribute && attribute.array instanceof Float32Array)
      return attribute.array;
    const data = new Float32Array(attribute.count * 3);
    // r128 getters return stored integer values even on normalized attributes.
    const array = attribute.isInterleavedBufferAttribute ? attribute.data.array : attribute.array;
    const signed = array instanceof Int8Array || array instanceof Int16Array;
    const scale = attribute.normalized ? 2 ** (8 * array.BYTES_PER_ELEMENT - Number(signed)) - 1 : 1;
    for (let v = 0; v < attribute.count; v++) {
      const xyz = [attribute.getX(v), attribute.getY(v), attribute.getZ(v)];
      for (let k = 0; k < 3; k++) data[v * 3 + k] = scale === 1 ? xyz[k] : Math.max(-1, xyz[k] / scale);
    }
    return data;
  }

  const channels = [];
  for (const name of ['position', 'normal']) {
    const attributes = source.morphAttributes[name];
    if (!attributes || !source.attributes[name]) continue;
    const base = components(source.attributes[name]);
    const output = new THREE.BufferAttribute(base.slice(), 3).setUsage(THREE.DynamicDrawUsage);
    geometry.setAttribute(name, output);
    const deltas = attributes.map(attribute => {
      const data = components(attribute);
      if (source.morphTargetsRelative) return data;
      return data.map((value, i) => value - base[i]);
    });
    channels.push({base, output, deltas});
  }
  mesh.geometry = geometry;
  // Disable the renderer's second morph pass. The original weights remain
  // available to the mixer via its closure.
  mesh.morphTargetInfluences = undefined;
  mesh.material = mesh.material.clone();
  mesh.material.morphTargets = mesh.material.morphNormals = false;
  mesh.frustumCulled = false;

  return function blend() {
    for (const {base, output, deltas} of channels) {
      const values = output.array;
      values.set(base);
      for (let i = 0; i < deltas.length; i++) {
        const w = weights[i], delta = deltas[i];
        if (!w || !delta) continue;
        for (let j = 0; j < values.length; j++) values[j] += w * delta[j];
      }
      output.needsUpdate = true;
    }
  };
}
