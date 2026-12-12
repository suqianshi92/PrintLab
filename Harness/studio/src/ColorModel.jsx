import React, {useEffect, useRef, useState} from 'react';
import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {Box, LoaderCircle} from 'lucide-react';

// A glTF node can own a group of primitives, and two nodes can instantiate
// the same source mesh. Only the node index matches the editable part ID.
function partId(object, parser) {
  for (let node = object; node; node = node.parent) {
    const index = parser.associations.get(node)?.nodes;
    if (parser.json.nodes?.[index]?.mesh != null) return `n${index}`;
  }
  return null;
}

function releaseModel(model) {
  const resources = new Set(), images = new Set();
  model.traverse(object => {
    if (object.isInstancedMesh) resources.add(object);
    if (object.skeleton) resources.add(object.skeleton);
    if (object.geometry) resources.add(object.geometry);
    for (const material of [object.material].flat()) {
      if (!material) continue;
      resources.add(material);
      for (const value of Object.values(material)) {
        if (!value?.isTexture) continue;
        resources.add(value);
        if (value.image?.close) images.add(value.image);
      }
    }
  });
  resources.forEach(resource => resource.dispose());
  images.forEach(image => image.close());
}

function createPreview(host, url, up, setStatus) {
  const renderer = new THREE.WebGLRenderer({alpha: true, antialias: true});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;
  const canvas = renderer.domElement;
  Object.assign(canvas.style, {display: 'block', width: '100%', height: '100%', cursor: 'grab'});
  canvas.setAttribute('aria-label', '轻点选择部件，拖动旋转，滚轮或双指缩放');
  host.appendChild(canvas);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(32, 1, .01, 100);
  const controls = new OrbitControls(camera, canvas);
  controls.enablePan = false;
  controls.enableDamping = true;
  controls.dampingFactor = .16;
  controls.rotateSpeed = .7;
  const key = new THREE.DirectionalLight(0xfffaf4, 2.1);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.radius = 5;
  const rim = new THREE.DirectionalLight(0xe4edff, 1.4);
  rim.position.set(2, 3, -4);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(), new THREE.ShadowMaterial({color: 0x182139, opacity: .18}));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(key, key.target, rim, new THREE.HemisphereLight(0xffffff, 0xd8d4ce, .86), floor);

  const parts = new Map(), ray = new THREE.Raycaster(), pointer = new THREE.Vector2();
  let disposed = false, renderId = 0, hoverId = 0, model, environment, props = {}, focus, hover, press;
  let autoFit = true;
  function invalidate() {
    if (disposed || renderId || !model) return;
    renderId = requestAnimationFrame(() => {
      renderId = 0;
      controls.update();
      renderer.render(scene, camera);
    });
  }
  controls.addEventListener('change', invalidate);
  controls.addEventListener('start', () => { autoFit = false; });

  function fit() {
    const box = new THREE.Box3();
    for (const part of parts.values()) if (part.id === focus || !focus) box.union(part.box);
    if (box.isEmpty()) return;
    const center = box.getCenter(new THREE.Vector3());
    const span = Math.max(...box.getSize(new THREE.Vector3()).toArray(), 1e-6);
    floor.position.set(center.x, box.min.y - span * .003, center.z);
    floor.scale.setScalar(span * 6);
    key.target.position.copy(center);
    key.position.set(-1.4, 3.6, 2.1).multiplyScalar(span).add(center);
    Object.assign(key.shadow.camera, {
      left: -span, right: span, top: span, bottom: -span, near: span, far: span * 8,
    });
    key.shadow.camera.updateProjectionMatrix();
    key.shadow.normalBias = span * .002;
    renderer.shadowMap.needsUpdate = true;

    // Fit the projected bounds in both portrait and landscape viewports.
    const eye = new THREE.Vector3(.48, .44, 1).normalize();
    const right = new THREE.Vector3().crossVectors(camera.up, eye).normalize();
    const top = new THREE.Vector3().crossVectors(eye, right);
    const slope = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * .77;
    let distance = span * .4;
    const p = new THREE.Vector3();
    for (const part of parts.values()) {
      if (focus && part.id !== focus) continue;
      const {min, max} = part.box;
      for (const x of [min.x, max.x]) for (const y of [min.y, max.y]) for (const z of [min.z, max.z]) {
        p.set(x, y, z).sub(center);
        distance = Math.max(distance, p.dot(eye) + Math.max(Math.abs(p.dot(right)) / camera.aspect, Math.abs(p.dot(top))) / slope);
      }
    }
    camera.near = span * .002;
    camera.far = distance * 12;
    camera.updateProjectionMatrix();
    controls.enableDamping = false;
    controls.update();
    controls.minDistance = span * .25;
    controls.maxDistance = distance * 4;
    controls.target.copy(center);
    camera.position.copy(eye).multiplyScalar(distance).add(center);
    controls.update();
    controls.enableDamping = true;
    autoFit = true;
    invalidate();
  }
  function resize() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    if (model && autoFit) fit();
    invalidate();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(host);
  resize();

  function paint() {
    for (const [mesh, part] of parts) {
      // Hiding a mesh via .visible would also hide its child nodes.
      mesh.layers.set(focus && part.id !== focus ? 1 : 0);
      const hex = !props.original && props.colors?.[part.id];
      let material = part.source;
      if (hex) {
        part.filament ??= new THREE.MeshStandardMaterial({
          roughness: .65, metalness: .02, side: part.source.side, flatShading: !mesh.geometry.attributes.normal,
        });
        part.filament.color.set(hex);
        material = part.filament;
      }
      if (hover && hover === part.id && !props.original && material.emissive) {
        if (part.highlightSource !== material) {
          part.highlight?.dispose();
          part.highlight = material.clone();
          part.highlightSource = material;
          part.highlight.emissive.addScalar(.035);
        }
        part.highlight.color.copy(material.color);
        material = part.highlight;
      }
      mesh.material = material;
    }
    invalidate();
  }
  function update(next, reset = false) {
    const nextFocus = next.isolated && next.selected && [...parts.values()].some(part => part.id === next.selected)
      ? next.selected : null;
    const reframe = reset || next.frame !== props.frame || nextFocus !== focus;
    const repaint = reframe || next.colors !== props.colors || next.original !== props.original;
    props = next;
    focus = nextFocus;
    if (reframe) hover = null;
    if (repaint) paint();
    if (reframe && model) fit();
  }

  function pick(event) {
    const rect = canvas.getBoundingClientRect();
    pointer.set(2 * (event.clientX - rect.left) / rect.width - 1, 1 - 2 * (event.clientY - rect.top) / rect.height);
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects([...parts.keys()], false)[0];
    return parts.get(hit?.object)?.id || null;
  }
  function mark(id) {
    cancelAnimationFrame(hoverId);
    hoverId = 0;
    canvas.style.cursor = press ? 'grabbing' : id ? 'pointer' : 'grab';
    if (id !== hover) { hover = id; paint(); }
  }
  const events = new AbortController();
  const listen = (type, fn) => canvas.addEventListener(type, fn, {signal: events.signal});
  listen('pointerdown', e => {
    press = e.isPrimary && e.button === 0 ? {id: e.pointerId, x: e.clientX, y: e.clientY} : null;
    mark(null);
  });
  const moved = e => Math.hypot(e.clientX - press.x, e.clientY - press.y) > (e.pointerType === 'touch' ? 8 : 4);
  listen('pointermove', e => {
    if (press && moved(e)) press = null;
    if (!e.buttons && e.pointerType === 'mouse') {
      cancelAnimationFrame(hoverId);
      hoverId = requestAnimationFrame(() => mark(pick(e)));
    }
  });
  listen('pointerup', e => {
    const id = press?.id === e.pointerId && !moved(e) && pick(e);
    press = null;
    mark(null);
    if (id) props.onSelect?.(id);
  });
  listen('pointercancel', () => { press = null; mark(null); });
  listen('pointerleave', () => mark(null));

  new GLTFLoader().loadAsync(url).then(({scene: root, parser}) => {
    if (disposed) { releaseModel(root); return; }
    model = root;
    if (up === 'z') model.rotation.x = -Math.PI / 2;
    model.updateMatrixWorld(true);
    model.traverse(mesh => {
      if (!mesh.isMesh) return;
      const bounds = mesh.isInstancedMesh ? mesh : mesh.geometry;
      if (!bounds.boundingBox) bounds.computeBoundingBox();
      const box = bounds.boundingBox.clone().applyMatrix4(mesh.matrixWorld);
      if (box.isEmpty()) return;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      parts.set(mesh, {box, id: partId(mesh, parser), source: mesh.material});
    });
    if (!parts.size) throw new Error('Empty model');
    const room = new RoomEnvironment(), pmrem = new THREE.PMREMGenerator(renderer);
    try {
      environment = pmrem.fromScene(room, .04, .1, 100, {size: 64});
      scene.environment = environment.texture;
      scene.environmentIntensity = .45;
    } finally { room.dispose(); pmrem.dispose(); }
    scene.add(model);
    update(props, true);
    setStatus('ready');
  }).catch(() => { if (!disposed) setStatus('error'); });

  return {update, dispose() {
    disposed = true;
    events.abort();
    observer.disconnect();
    cancelAnimationFrame(hoverId);
    cancelAnimationFrame(renderId);
    controls.dispose();
    for (const [mesh, part] of parts) {
      mesh.material = part.source;
      part.filament?.dispose();
      part.highlight?.dispose();
    }
    if (model) releaseModel(model);
    environment?.dispose();
    key.shadow.dispose();
    floor.geometry.dispose();
    floor.material.dispose();
    renderer.dispose();
    canvas.remove();
  }};
}

export default function ColorModel({url, colors, selected, onSelect, original = false, isolated = false, frame = 0, up = 'y'}) {
  const host = useRef(null), preview = useRef(null);
  const [status, setStatus] = useState('loading');
  useEffect(() => {
    if (!url) { setStatus('empty'); return; }
    setStatus('loading');
    try { preview.current = createPreview(host.current, url, up, setStatus); }
    catch { setStatus('error'); }
    return () => { preview.current?.dispose(); preview.current = null; };
  }, [url, up]);
  useEffect(() => {
    preview.current?.update({colors, selected, onSelect, original, isolated, frame});
  }, [url, up, colors, selected, onSelect, original, isolated, frame]);
  return <div className="color-model" style={{position: 'absolute', inset: 0}}>
    <div ref={host} style={{position: 'absolute', inset: 0}}/>
    {status === 'loading' && <div className="model-loading" role="status"><LoaderCircle className="spin" size={22}/>载入模型</div>}
    {(status === 'error' || status === 'empty') && <div className="model-empty" role="status"><Box size={32}/>{status === 'error' ? '三维预览暂不可用' : '模型预览待生成'}</div>}
  </div>;
}
