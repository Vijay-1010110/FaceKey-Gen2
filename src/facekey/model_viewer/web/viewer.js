/* Local Three.js viewer. Data and morph weights remain on this computer. */
(function () {
  'use strict';
  const status = document.getElementById('status');
  window.facekey = { state: 'ready', error: '', names: [], counts: {} };
  let renderer, scene, camera, controls, current = null, targets = new Map(), baseDistance = null;
  let poseHead = null;
  // Only count animation-loop draws. A screenshot forces an extra render
  // and cannot by itself establish that ordinary playback is progressing.
  const progress = window.facekey.progress = { poses: 0, drawnPose: 0, draws: 0, subframes: 0 };
  let segment = null;
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = .91;
    renderer.setSize(window.innerWidth, window.innerHeight);
    document.body.appendChild(renderer.domElement);
    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x202731);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x888594, .91));
    const key = new THREE.DirectionalLight(0xfff4eb, 1.35);
    key.position.set(2.4, 2, 3); scene.add(key);
    const fill = new THREE.DirectionalLight(0xe2eaff, 0.36);
    fill.position.set(-2, 1, 2); scene.add(fill);
    camera = new THREE.PerspectiveCamera(30, window.innerWidth / window.innerHeight, .001, 10000);
    camera.position.set(0, 1.6, 2);
    controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = .12;
    window.addEventListener('resize', () => {
      camera.aspect = window.innerWidth / Math.max(1, window.innerHeight);
      camera.updateProjectionMatrix(); renderer.setSize(window.innerWidth, window.innerHeight);
    });
    function draw() {
      requestAnimationFrame(draw);
      controls.update();
      if (segment) {
        const {start, weights, angles, curve} = segment;
        const u = Math.min(1, (performance.now() - start) / curve.ms);
        const pose = {}, head = angles && angles.slice();
        for (const [name, points] of Object.entries(curve.morphs))
          pose[name] = facekeyHermite(weights[name], points, u, 0, 1);
        if (head) for (const [axis, points] of Object.entries(curve.head)) {
          const limit = [40,65,45][axis];
          head[axis] = facekeyHermite(angles[axis], points, u, -limit, limit);
        }
        applyPose(pose, head);
        if (u >= 1) segment = null;
        else progress.subframes++;
      }
      renderer.render(scene, camera);
      if (current && !renderer.getContext().isContextLost()) {
        progress.drawnPose = progress.poses;
        progress.draws++;
      }
    }
    draw();
  } catch (e) {
    window.facekey.state = 'error'; window.facekey.error = 'WebGL initialization failed: ' + e;
    status.textContent = window.facekey.error;
  }
  function frameHead(root) {
    root.updateMatrixWorld(true);
    let head = root.getObjectByName('Head_Mesh');
    if (!head) root.traverse(o => { if (!head && o.isMesh && /head|face/i.test(o.name)) head = o; });
    const box = new THREE.Box3().setFromObject(head || root);
    if (box.isEmpty()) return;
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    const diameter = Math.max(size.x, size.y, size.z, .01);
    controls.target.copy(center);
    baseDistance = diameter * 2.6;
    camera.position.set(center.x, center.y, center.z + baseDistance);
    camera.near = Math.max(.001, diameter / 1000);
    camera.far = Math.max(100, diameter * 100);
    camera.updateProjectionMatrix(); controls.update();
  }
  window.loadFacekeyModel = function (url) {
    if (!renderer) return;
    window.facekey.state = 'loading'; window.facekey.error = '';
    status.textContent = 'Loading the local model…';
    const loader = new THREE.GLTFLoader();
    loader.load(url, gltf => {
      if (current) scene.remove(current);
      segment = null;
      current = gltf.scene; scene.add(current); targets = new Map();
      current.traverse(o => {
        if (!o.isMesh || !o.morphTargetDictionary || !o.morphTargetInfluences) return;
        const values = o.morphTargetInfluences;
        values.fill(0);
        const blend = facekeyMixer(o);
        // The enclosed dental meshes otherwise get full exterior lighting.
        if (o.name === 'Teeth_Mesh' && o.material.name === 'Teeth') {
          o.material.color.multiplyScalar(.48);
          o.material.roughness = .9;
        }
        if (o.name === 'Tongue_Mesh') o.material.color.multiplyScalar(.62);
        for (const [name, index] of Object.entries(o.morphTargetDictionary)) {
          if (!targets.has(name)) targets.set(name, []);
          targets.get(name).push([values, index, blend]);
        }
      });
      poseHead = facekeyHeadRig(current);
      window.facekey.headRig = !!poseHead;
      window.facekey.names = Array.from(targets.keys()).sort();
      window.facekey.counts = Object.fromEntries(Array.from(targets, ([k, v]) => [k, v.length]));
      window.facekey.state = 'loaded';
      frameHead(current);
      status.textContent = window.facekey.names.length + ' morph controls • drag to orbit • wheel to zoom';
    }, undefined, error => {
      window.facekey.state = 'error'; window.facekey.error = String(error);
      status.textContent = 'Could not load GLB: ' + window.facekey.error;
    });
  };
  function applyPose(weights, headAngles) {
    if (poseHead) poseHead(headAngles);
    const changed = new Set();
    for (const [name, value] of Object.entries(weights)) {
      if (!Number.isFinite(value) || !targets.has(name)) continue;
      for (const [values, index, blend] of targets.get(name)) {
        const next = Math.max(0, Math.min(1, value));
        if (values[index] === next) continue;
        values[index] = next;
        changed.add(blend);
      }
    }
    for (const blend of changed) blend();
  }
  window.setFacekeyWeights = function (weights, headAngles, curve) {
    applyPose(weights, headAngles);
    segment = curve && curve.ms > 0
      ? { start: performance.now(), weights, angles: headAngles, curve } : null;
    progress.poses++;
  };
  window.resetFacekeyView = function () { if (current) frameHead(current); };
  window.getFacekeyView = function () {
    if (!current || !baseDistance) throw new Error('No model is loaded');
    const offset = camera.position.clone().sub(controls.target);
    const distance = offset.length();
    return {
      yaw_degrees: Math.atan2(offset.x, offset.z) * 180 / Math.PI,
      pitch_degrees: Math.atan2(offset.y, Math.hypot(offset.x, offset.z)) * 180 / Math.PI,
      zoom: baseDistance / Math.max(distance, 0.000001),
      target: [controls.target.x, controls.target.y, controls.target.z]
    };
  };
  window.setFacekeyView = function (yaw, pitch, zoom) {
    if (!current || !baseDistance) throw new Error('No model is loaded');
    if (![yaw, pitch, zoom].every(Number.isFinite) || Math.abs(yaw) > 180 || Math.abs(pitch) > 80 || zoom < 0.2 || zoom > 5)
      throw new Error('View is outside the supported range');
    const a = yaw * Math.PI / 180, b = pitch * Math.PI / 180, r = baseDistance / zoom;
    camera.position.set(controls.target.x + r * Math.sin(a) * Math.cos(b),
                        controls.target.y + r * Math.sin(b),
                        controls.target.z + r * Math.cos(a) * Math.cos(b));
    controls.update();
    return window.getFacekeyView();
  };
  // Render immediately before capture: WebGL does not preserve its drawing
  // buffer after a frame by default. The downscaled copy limits IPC payloads.
  window.captureFacekeyFrame = function (maxWidth) {
    if (!renderer || !current || window.facekey.state !== 'loaded')
      throw new Error('No model is loaded');
    const source = renderer.domElement;
    renderer.render(scene, camera);
    const scale = Math.min(1, maxWidth / Math.max(1, source.width));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(source.width * scale));
    canvas.height = Math.max(1, Math.round(source.height * scale));
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Unable to create image capture');
    context.drawImage(source, 0, 0, canvas.width, canvas.height);
    return { data: canvas.toDataURL('image/png'), width: canvas.width, height: canvas.height };
  };
})();
