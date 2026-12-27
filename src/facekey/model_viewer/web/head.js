/* Pose in world axes, relative to the imported rest pose. Never move the camera. */
'use strict';
function facekeyHeadRig(root) {
  root.updateMatrixWorld(true);
  function findBone(name) {
    let found = null;
    root.traverse(o => {
      if (o.isBone && o.name.toLowerCase() === name) found = o;
    });
    return found;
  }
  const head = findBone('head');
  if (!head) return null;
  const neck = findBone('neck');
  const split = neck && head.parent === neck;
  const restHead = head.getWorldQuaternion(new THREE.Quaternion());
  const restNeck = split && neck.getWorldQuaternion(new THREE.Quaternion());
  const parent = (split ? neck : head).parent;
  const parentInverse = parent.getWorldQuaternion(new THREE.Quaternion()).invert();
  const rotation = new THREE.Quaternion(), neckWorld = new THREE.Quaternion();
  const radians = THREE.MathUtils.degToRad;
  return function apply(angles) {
    if (!Array.isArray(angles) || angles.length !== 3 || !angles.every(Number.isFinite)) return;
    const [pitch, yaw, roll] = angles.map(radians);
    rotation.setFromEuler(new THREE.Euler(pitch, yaw, roll, 'ZYX'));
    if (split) {
      // A quarter of the rotation at the neck moves the head pivot as well.
      neckWorld.identity().slerp(rotation, .25).multiply(restNeck);
      neck.quaternion.copy(parentInverse).multiply(neckWorld);
      head.quaternion.copy(neckWorld).invert().multiply(rotation).multiply(restHead);
    } else {
      head.quaternion.copy(parentInverse).multiply(rotation).multiply(restHead);
    }
  };
}
