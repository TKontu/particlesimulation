// Interactive 3D browser viewer for particlesimulation 1.0 mm FZG C-PT and M1-035 snapshots.
// Built on the shared model-review-a shell (settings left, results right, report behind link).
// LLM-built (R26/A148), not expert-reviewed.
import { createReview } from "./style-a/model-review.js";

const DATA_BASE = "viewer3d_data";
const MANIFEST_URL = `${DATA_BASE}/manifest.json`;

// Perceptually ordered colour ramps (data colours match ctx.setLegend).
const SPEED_RAMP = ["#1d4ed8", "#0284c7", "#14b8a6", "#f59e0b", "#dc2626"];
const PRESSURE_RAMP = ["#2563eb", "#60a5fa", "#cbd5e1", "#f87171", "#dc2626"];

function hexToRgb01(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255];
}
const SPEED_RGB = SPEED_RAMP.map(hexToRgb01);
const PRESSURE_RGB = PRESSURE_RAMP.map(hexToRgb01);

function sampleRamp(rgbStops, t) {
  const c = Math.max(0, Math.min(1, t));
  const pos = c * (rgbStops.length - 1);
  const i = Math.min(rgbStops.length - 2, Math.floor(pos));
  const f = pos - i;
  const a = rgbStops[i], b = rgbStops[i + 1];
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
}

// Real typographic minus for negative numbers.
function fmtNum(v, digits = 2) {
  if (v == null || !Number.isFinite(v)) return "\u2014";
  const s = Math.abs(v).toFixed(digits);
  return v < 0 ? `\u2212${s}` : s;
}
function fmtInt(v) {
  if (v == null || !Number.isFinite(v)) return "\u2014";
  return Math.round(v).toLocaleString("en-US");
}
function fmtSigned(v, digits = 2) {
  if (v == null || !Number.isFinite(v)) return "\u2014";
  const s = Math.abs(v).toFixed(digits);
  return v < 0 ? `\u2212${s}` : `+${s}`;
}

const state = {
  manifest: null,
  caseObj: null,
  frameIdx: 0,
  colorMode: "speed",
  pointSize: 1.8,
  showHousing: true,
  showBodies: true,
  showOil: true,
  playing: false,
  playRate: 1,
  sectionOn: false,
  loadingFrameKey: null,
};

const frameCache = new Map(); // frame.file -> Float32Array (stride 5)
let stopLoop = null;
let playAccum = 0;

// UI handles populated during settings/results construction.
let caseSelect, frameSlider, playBtn, rateSeg, colorSelect, sizeSlider, viewSeg;
let kpisEl, summaryEl;

// Scene groups & materials populated per case.
let caseGroup = null;
let housingGroup = null;
let bodiesGroup = null;
let pointsObj = null;
let pickTargets = [];
let bodyGroupsByLabel = new Map();
let clipMaterials = [];
let themeMaterials = { housingEdges: [], gearEdges: [], housingShell: [], windowEdges: [] };
let viewPresets = {
  front: { label: "Front XY", dir: [0, 0, 1], dist: 380, target: [0, 0, 0] },
  top: { label: "Top XZ", dir: [0, 1, 0.001], dist: 400, target: [0, 0, 0] },
  iso: { label: "Iso", dir: [0.85, 0.55, 1.05], dist: 400, target: [0, 0, 0] },
  mesh: { label: "Mesh Zoom", dir: [0.16, 0.12, 1.0], dist: 165, target: [0, 0, 0] },
};

function isEffectivelyVisible(obj) {
  let cur = obj;
  while (cur) {
    if (!cur.visible) return false;
    cur = cur.parent;
  }
  return true;
}

const ctx = createReview({
  title: "particlesimulation \u00b7 3D viewer",
  meta: "1.0 mm FZG C-PT & M1-035 splash snapshots",
  reportUrl: "index.html",
  fov: 32,
  near: 0.5,
  far: 20000,
  homeView: "iso",
  views: viewPresets,
  section: {
    label: "Mid-plane section",
    onToggle: (on) => {
      state.sectionOn = on;
      applyClip();
    },
  },
  pick: {
    targets: () => pickTargets.filter(isEffectivelyVisible),
    resolve: (obj) => {
      let cur = obj;
      while (cur) {
        if (cur.userData && cur.userData.partInfo) return cur;
        cur = cur.parent;
      }
      return null;
    },
    highlight: (hov, sel) => {
      for (const t of pickTargets) {
        const active = t === hov || t === sel;
        t.traverse((child) => {
          if (child.isMesh && child.material && child.material.emissive) {
            child.material.emissive.setHex(active ? 0x263244 : 0x000000);
          }
        });
      }
    },
    describe: (obj) => describePart(obj.userData.partInfo),
    emptyText: "Click or tap a gear, rotor, tank, or housing wall to pin its parameters and steady loads.",
  },
  shortcuts: [
    { key: "Space", keys: [" "], label: "Play / pause time steps", run: () => togglePlay() },
    {
      key: "\u2192 / \u2190",
      keys: ["ArrowRight", "ArrowLeft"],
      label: "Next / previous time step",
      run: (e) => stepFrame(e.key === "ArrowRight" ? 1 : -1),
    },
  ],
  settings: (el, { ui, setView }) => {
    const gCase = ui.group("Case");
    el.appendChild(gCase);
    caseSelect = ui.select({
      label: "Simulation",
      value: "",
      options: [["", "Loading\u2026"]],
      onChange: (id) => selectCase(id),
    });
    gCase.body.appendChild(caseSelect);

    const gTime = ui.group("Time step");
    el.appendChild(gTime);
    frameSlider = ui.slider({
      label: "Snapshot",
      min: 0,
      max: 0,
      step: 1,
      value: 0,
      format: (idx) => formatFrameLabel(idx),
      onInput: (idx) => {
        if (state.playing) setPlaying(false);
        showFrame(Math.round(idx));
      },
    });
    playBtn = ui.button("Play", () => togglePlay(), { iconName: "play", pressed: false, title: "Play / pause (Space)" });
    rateSeg = ui.segmented({
      label: "Playback rate",
      value: "1",
      options: [["0.5", "0.5\u00d7"], ["1", "1\u00d7"], ["2", "2\u00d7"]],
      onChange: (v) => { state.playRate = parseFloat(v) || 1; },
    });
    const playRow = ui.h("div", { class: "mr-inline" });
    playRow.append(playBtn, rateSeg);
    gTime.body.append(frameSlider, playRow);

    const gDisp = ui.group("Display");
    el.appendChild(gDisp);
    colorSelect = ui.select({
      label: "Colour by",
      value: state.colorMode,
      options: [["speed", "Speed [m/s]"], ["pressure", "Pressure [kPa]"]],
      onChange: (v) => {
        state.colorMode = v;
        recolorCurrentFrame();
        updateLegend();
        ctx.requestRender();
      },
    });
    sizeSlider = ui.slider({
      label: "Particle size",
      min: 0.8,
      max: 4.0,
      step: 0.2,
      value: state.pointSize,
      unit: "mm",
      format: (v) => v.toFixed(1),
      onInput: (v) => {
        state.pointSize = v;
        if (pointsObj) pointsObj.material.size = v;
        ctx.requestRender();
      },
    });
    const layers = ui.switches([
      {
        label: "Housing",
        value: state.showHousing,
        onChange: (on) => {
          state.showHousing = on;
          if (housingGroup) housingGroup.visible = on;
          ctx.requestRender();
        },
      },
      {
        label: "Gears / Rotor",
        value: state.showBodies,
        onChange: (on) => {
          state.showBodies = on;
          if (bodiesGroup) bodiesGroup.visible = on;
          ctx.requestRender();
        },
      },
      {
        label: "Oil particles",
        value: state.showOil,
        onChange: (on) => {
          state.showOil = on;
          if (pointsObj) pointsObj.visible = on;
          ctx.requestRender();
        },
      },
    ]);
    gDisp.body.append(colorSelect, sizeSlider, layers);

    const gCam = ui.group("Camera");
    el.appendChild(gCam);
    viewSeg = ui.segmented({
      label: "Camera preset",
      value: "iso",
      options: [
        ["front", "Front XY", { "data-view": "front" }],
        ["top", "Top XZ", { "data-view": "top" }],
        ["iso", "Iso", { "data-view": "iso" }],
        ["mesh", "Mesh Zoom", { "data-view": "mesh" }],
      ],
      onChange: (name) => setView(name),
    });
    gCam.body.appendChild(viewSeg);
  },
  results: (el, { ui }) => {
    const gState = ui.group("Current state", { collapsible: false });
    el.appendChild(gState);
    kpisEl = gState.body;

    const gSel = ui.group("Selected part");
    el.appendChild(gSel);
    gSel.body.appendChild(ui.selection());

    const gSum = ui.group("Frame & case summary");
    el.appendChild(gSum);
    summaryEl = gSum.body;

    const gLeg = ui.group("Legend");
    el.appendChild(gLeg);
    gLeg.body.appendChild(ui.legend());

    el.appendChild(ui.reportLink("Back to review log"));
  },
  fitObject: () => caseGroup || ctx.scene,
  onTheme: (theme) => applyThemeColors(theme),
});

const { THREE, scene, ui } = ctx;
const clipPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0);

function applyClip() {
  const planes = state.sectionOn ? [clipPlane] : [];
  for (const m of clipMaterials) {
    m.clippingPlanes = planes;
    m.needsUpdate = true;
  }
  ctx.requestRender();
}

function applyThemeColors(theme) {
  const dark = theme === "dark";
  const housingEdgeColor = dark ? 0x9aa4b2 : 0x475569;
  const gearEdgeColor = dark ? 0xcbd5e1 : 0x334155;
  const shellOpacity = dark ? 0.06 : 0.08;
  const shellColor = dark ? 0x94a3b8 : 0x64748b;
  const winColor = dark ? 0x2dd4bf : 0x0f766e;

  for (const m of themeMaterials.housingEdges) m.color.setHex(housingEdgeColor);
  for (const m of themeMaterials.gearEdges) m.color.setHex(gearEdgeColor);
  for (const m of themeMaterials.housingShell) {
    m.color.setHex(shellColor);
    m.opacity = shellOpacity;
  }
  for (const m of themeMaterials.windowEdges) m.color.setHex(winColor);
}

function formatFrameLabel(idx) {
  const c = state.caseObj;
  if (!c || !c.frames || !c.frames.length) return "\u2014";
  const i = Math.max(0, Math.min(c.frames.length - 1, Math.round(idx)));
  const f = c.frames[i];
  return `t = ${f.time_s.toFixed(3)} s (${i + 1} / ${c.frames.length})`;
}

function setPlaying(on) {
  state.playing = !!on;
  playBtn.setAttribute("aria-pressed", String(state.playing));
  playBtn.setLabel(state.playing ? "Pause" : "Play", state.playing ? "pause" : "play");
  if (stopLoop) {
    stopLoop();
    stopLoop = null;
  }
  if (state.playing) {
    playAccum = 0;
    stopLoop = ctx.loop((dt) => {
      if (!state.caseObj || state.loadingFrameKey) return;
      playAccum += dt * state.playRate;
      const stepPeriod = 0.85;
      if (playAccum >= stepPeriod) {
        playAccum = 0;
        const n = state.caseObj.frames.length;
        const next = (state.frameIdx + 1) % n;
        frameSlider.set(next, false);
        showFrame(next);
      }
    });
  }
}

function togglePlay() {
  if (!state.caseObj || state.caseObj.frames.length <= 1) return;
  setPlaying(!state.playing);
}

function stepFrame(delta) {
  if (!state.caseObj || !state.caseObj.frames.length) return;
  if (state.playing) setPlaying(false);
  const n = state.caseObj.frames.length;
  const next = (state.frameIdx + delta + n) % n;
  frameSlider.set(next, false);
  showFrame(next);
}

function disposeGroup(group) {
  if (!group) return;
  group.traverse((obj) => {
    if (obj.geometry) obj.geometry.dispose();
    if (obj.material) {
      if (Array.isArray(obj.material)) obj.material.forEach((m) => m.dispose());
      else obj.material.dispose();
    }
  });
  scene.remove(group);
}

function updateViewsForCase(c) {
  const [hx, hy, hz] = c.geometry.housing.size_mm;
  const diag = Math.hypot(hx, hy, hz);
  viewPresets.front.dist = Math.round(Math.max(hx, hy) * 1.45);
  viewPresets.front.target = [0, 0, 0];
  viewPresets.top.dist = Math.round(Math.max(hx, hz) * 1.55);
  viewPresets.top.target = [0, 0, 0];
  viewPresets.iso.dist = Math.round(diag * 1.35);
  viewPresets.iso.target = [0, 0, 0];

  if (c.kind === "fzg_cpt") {
    viewPresets.mesh.dist = 155;
    viewPresets.mesh.target = [0, 0, 0];
  } else {
    // M1-035: zoom on disk rim & collector window splash zone
    viewPresets.mesh.dist = 235;
    viewPresets.mesh.target = [40, 35, 0];
  }
}

function buildCaseGeometry(c) {
  disposeGroup(caseGroup);
  ctx.select(null);

  caseGroup = new THREE.Group();
  housingGroup = new THREE.Group();
  bodiesGroup = new THREE.Group();
  housingGroup.visible = state.showHousing;
  bodiesGroup.visible = state.showBodies;
  caseGroup.add(housingGroup, bodiesGroup);

  pickTargets = [];
  bodyGroupsByLabel = new Map();
  clipMaterials = [];
  themeMaterials = { housingEdges: [], gearEdges: [], housingShell: [], windowEdges: [] };

  // 1. Housing shell + wireframe + rest bath reference outline
  const [hx, hy, hz] = c.geometry.housing.size_mm;
  const housingBoxGeo = new THREE.BoxGeometry(hx, hy, hz);
  const housingShellMat = new THREE.MeshStandardMaterial({
    color: 0x64748b,
    transparent: true,
    opacity: 0.08,
    depthWrite: false,
    roughness: 0.7,
    metalness: 0.1,
    side: THREE.BackSide, // interior faces only so front walls never occlude gear/disk picking or wash out oil
  });
  clipMaterials.push(housingShellMat);
  themeMaterials.housingShell.push(housingShellMat);

  const housingShell = new THREE.Mesh(housingBoxGeo, housingShellMat);
  housingShell.userData.partInfo = { kind: "housing", label: "housing", geom: c.geometry.housing };
  const housingEdgeMat = new THREE.LineBasicMaterial({ color: 0x475569, transparent: true, opacity: 0.75 });
  clipMaterials.push(housingEdgeMat);
  themeMaterials.housingEdges.push(housingEdgeMat);
  const housingEdges = new THREE.LineSegments(new THREE.EdgesGeometry(housingBoxGeo), housingEdgeMat);
  housingGroup.add(housingShell, housingEdges);
  pickTargets.push(housingShell);

  // Rest bath line on front & back housing walls
  if (c.geometry.housing.fill_height_mm > 0) {
    const yBath = c.geometry.housing.fill_height_y_mm;
    const bathPts = [
      new THREE.Vector3(-hx / 2, yBath, -hz / 2),
      new THREE.Vector3(hx / 2, yBath, -hz / 2),
      new THREE.Vector3(hx / 2, yBath, hz / 2),
      new THREE.Vector3(-hx / 2, yBath, hz / 2),
      new THREE.Vector3(-hx / 2, yBath, -hz / 2),
    ];
    const bathGeo = new THREE.BufferGeometry().setFromPoints(bathPts);
    const bathMat = new THREE.LineBasicMaterial({ color: 0xd97706, transparent: true, opacity: 0.55 });
    clipMaterials.push(bathMat);
    housingGroup.add(new THREE.Line(bathGeo, bathMat));
  }

  // Collector window frame (M1-035)
  if (c.geometry.window) {
    const w = c.geometry.window;
    const [cx, cy, cz] = w.centre_mm;
    const [ux, uy, uz] = w.axis_u;
    const [vx, vy, vz] = w.axis_v;
    const [hu, hv] = w.half_extents_mm;
    const corner = (su, sv) => new THREE.Vector3(
      cx + su * hu * ux + sv * hv * vx,
      cy + su * hu * uy + sv * hv * vy,
      cz + su * hu * uz + sv * hv * vz
    );
    const loopPts = [corner(-1, -1), corner(1, -1), corner(1, 1), corner(-1, 1), corner(-1, -1)];
    const winGeo = new THREE.BufferGeometry().setFromPoints(loopPts);
    const winMat = new THREE.LineBasicMaterial({ color: 0x0f766e });
    clipMaterials.push(winMat);
    themeMaterials.windowEdges.push(winMat);
    housingGroup.add(new THREE.Line(winGeo, winMat));
  }

  // 2. Rigid bodies (gears, rotating disk, collector tank)
  for (const b of c.geometry.bodies) {
    const grp = new THREE.Group();
    grp.position.set(b.centre_mm[0], b.centre_mm[1], b.centre_mm[2]);
    grp.userData.partInfo = { kind: "body", label: b.label, body: b };

    if (b.kind === "involute_gear" || b.kind === "gear") {
      const shape = new THREE.Shape();
      const poly = b.polygon_xy_mm;
      shape.moveTo(poly[0][0], poly[0][1]);
      for (let i = 1; i < poly.length; i++) shape.lineTo(poly[i][0], poly[i][1]);
      shape.closePath();

      const extrudeGeo = new THREE.ExtrudeGeometry(shape, {
        depth: b.face_width_mm,
        bevelEnabled: false,
        curveSegments: 1,
      });
      extrudeGeo.translate(0, 0, -b.face_width_mm / 2);

      const isPinion = b.label === "pinion";
      const gearMat = new THREE.MeshStandardMaterial({
        color: isPinion ? 0x94a3b8 : 0x64748b,
        metalness: 0.45,
        roughness: 0.38,
        side: THREE.DoubleSide,
      });
      clipMaterials.push(gearMat);
      const gearMesh = new THREE.Mesh(extrudeGeo, gearMat);

      const edgeMat = new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.5 });
      clipMaterials.push(edgeMat);
      themeMaterials.gearEdges.push(edgeMat);
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(extrudeGeo, 28), edgeMat);

      grp.add(gearMesh, edges);
    } else if (b.kind === "cylinder") {
      const cylGeo = new THREE.CylinderGeometry(b.radius_mm, b.radius_mm, b.length_mm, 96);
      cylGeo.rotateX(Math.PI / 2); // align cylinder axis with Z
      const cylMat = new THREE.MeshStandardMaterial({
        color: 0x8b95a5,
        metalness: 0.45,
        roughness: 0.36,
        side: THREE.DoubleSide,
      });
      clipMaterials.push(cylMat);
      const cylMesh = new THREE.Mesh(cylGeo, cylMat);

      const edgeMat = new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.55 });
      clipMaterials.push(edgeMat);
      themeMaterials.gearEdges.push(edgeMat);
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(cylGeo, 25), edgeMat);

      // Index spoke line on both faces so rotation angle is visually legible
      const zFace = b.length_mm / 2 + 0.15;
      const spokeGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(0, 0, zFace),
        new THREE.Vector3(b.radius_mm * 0.92, 0, zFace),
        new THREE.Vector3(0, 0, -zFace),
        new THREE.Vector3(b.radius_mm * 0.92, 0, -zFace),
      ]);
      const spoke = new THREE.LineSegments(spokeGeo, edgeMat);

      grp.add(cylMesh, edges, spoke);
    } else if (b.kind === "box") {
      const [bx, by, bz] = b.size_mm;
      const boxGeo = new THREE.BoxGeometry(bx, by, bz);
      const boxMat = new THREE.MeshStandardMaterial({
        color: 0x64748b,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
        roughness: 0.6,
        metalness: 0.15,
        side: THREE.DoubleSide,
      });
      clipMaterials.push(boxMat);
      const boxMesh = new THREE.Mesh(boxGeo, boxMat);
      const edgeMat = new THREE.LineBasicMaterial({ color: 0x475569, transparent: true, opacity: 0.75 });
      clipMaterials.push(edgeMat);
      themeMaterials.housingEdges.push(edgeMat);
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(boxGeo), edgeMat);
      grp.add(boxMesh, edges);
    }

    bodiesGroup.add(grp);
    bodyGroupsByLabel.set(b.label, grp);
    pickTargets.push(grp);
  }

  // 3. Oil particle Points container
  const ptGeo = new THREE.BufferGeometry();
  const ptMat = new THREE.PointsMaterial({
    size: state.pointSize,
    sizeAttenuation: true,
    vertexColors: true,
    transparent: true,
    opacity: 0.92,
  });
  clipMaterials.push(ptMat);
  pointsObj = new THREE.Points(ptGeo, ptMat);
  pointsObj.visible = state.showOil;
  pointsObj.frustumCulled = false;
  caseGroup.add(pointsObj);

  scene.add(caseGroup);
  applyThemeColors(ctx.theme);
  applyClip();
}

function fillColorsForArray(data, caseObj, mode) {
  const n = data.length / 5;
  const colors = new Float32Array(n * 3);
  const bounds = caseObj.color_bounds;

  if (mode === "speed") {
    const hi = Math.max(bounds.speed_p99_m_s || 1.0, 0.5);
    for (let i = 0; i < n; i++) {
      const v = data[i * 5 + 3];
      const [r, g, b] = sampleRamp(SPEED_RGB, v / hi);
      colors[i * 3] = r;
      colors[i * 3 + 1] = g;
      colors[i * 3 + 2] = b;
    }
  } else {
    const lim = Math.max(bounds.pressure_abs_p98_kpa || 5.0, 1.0);
    const inv2Lim = 1 / (2 * lim);
    for (let i = 0; i < n; i++) {
      const p = data[i * 5 + 4];
      const t = (p + lim) * inv2Lim;
      const [r, g, b] = sampleRamp(PRESSURE_RGB, t);
      colors[i * 3] = r;
      colors[i * 3 + 1] = g;
      colors[i * 3 + 2] = b;
    }
  }
  return colors;
}

function applyFrameData(data, frameMeta) {
  const n = data.length / 5;
  const positions = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    positions[i * 3] = data[i * 5];
    positions[i * 3 + 1] = data[i * 5 + 1];
    positions[i * 3 + 2] = data[i * 5 + 2];
  }
  const colors = fillColorsForArray(data, state.caseObj, state.colorMode);
  const geo = pointsObj.geometry;
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  geo.computeBoundingSphere();

  // Rotate rigid bodies to exact solver angle at frameMeta.time_s
  for (const [label, grp] of bodyGroupsByLabel.entries()) {
    const ang = frameMeta.angles_rad?.[label];
    if (typeof ang === "number") grp.rotation.z = ang;
  }
}

function recolorCurrentFrame() {
  const c = state.caseObj;
  if (!c || !pointsObj) return;
  const frameMeta = c.frames[state.frameIdx];
  const data = frameCache.get(frameMeta.file);
  if (!data) return;
  const colors = fillColorsForArray(data, c, state.colorMode);
  pointsObj.geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  pointsObj.geometry.attributes.color.needsUpdate = true;
}

async function fetchFrame(frameMeta) {
  const cached = frameCache.get(frameMeta.file);
  if (cached) return cached;

  const url = `${DATA_BASE}/${frameMeta.file}`;
  state.loadingFrameKey = frameMeta.file;
  ctx.progress(-1, `Loading ${frameMeta.file}\u2026`);
  try {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
    const buf = await res.arrayBuffer();
    const arr = new Float32Array(buf);
    if (arr.length !== frameMeta.rendered_particles * 5) {
      throw new Error(`Unexpected frame size for ${frameMeta.file}`);
    }
    frameCache.set(frameMeta.file, arr);
    return arr;
  } finally {
    if (state.loadingFrameKey === frameMeta.file) {
      state.loadingFrameKey = null;
      ctx.progress(null);
    }
  }
}

async function showFrame(idx) {
  const c = state.caseObj;
  if (!c || !c.frames.length) return;
  const clamped = Math.max(0, Math.min(c.frames.length - 1, idx));
  state.frameIdx = clamped;
  const frameMeta = c.frames[clamped];

  // Update body angles immediately even while particles load
  for (const [label, grp] of bodyGroupsByLabel.entries()) {
    const ang = frameMeta.angles_rad?.[label];
    if (typeof ang === "number") grp.rotation.z = ang;
  }

  try {
    const data = await fetchFrame(frameMeta);
    // Guard against stale async completion after switching case/frame
    if (state.caseObj !== c || state.frameIdx !== clamped) return;
    applyFrameData(data, frameMeta);
    updateResultsPanel();
    ctx.refreshSelection();
    ctx.requestRender();
  } catch (err) {
    ctx.fail(`Failed to load frame: ${err?.message || err}`);
  }
}

function updateResultsPanel() {
  const c = state.caseObj;
  if (!c) return;
  const k = c.kpis;
  const f = c.frames[state.frameIdx];

  if (k.kind === "fzg_cpt") {
    const zText = k.liu_z_score != null ? `${fmtSigned(k.liu_z_score, 2)} \u03c3` : "Qual.";
    const zSub = k.liu_measured_w != null
      ? `Liu ${fmtNum(k.liu_measured_w, 1)} \u00b1 ${fmtNum(k.liu_measured_sd_w, 1)} W`
      : "Oil distribution only";

    const bandChipStatus =
      k.liu_band_status === "within_1sd" || k.liu_band_status === "within_2sd" ? "pass"
      : k.liu_band_status === "qualitative_only" ? "warn"
      : "fail";
    const bandChipVal =
      k.liu_band_status === "within_1sd" ? "\u2264 1\u03c3"
      : k.liu_band_status === "within_2sd" ? "\u2264 2\u03c3"
      : k.liu_band_status === "qualitative_only" ? "qual."
      : "> 2\u03c3";

    const guardPct = k.guard_impulse_ratio_upper * 100;
    const guardStatus = guardPct <= 3.0 ? "pass" : guardPct <= 5.0 ? "warn" : "fail";

    kpisEl.innerHTML = `
      <div class="mr-kpis">
        <div class="mr-kpi">Total power<b>${fmtNum(k.p_total_w, 2)}<span class="u">W</span></b>P<sub>1</sub> ${fmtNum(k.p_pinion_w, 2)} &middot; P<sub>2</sub> ${fmtNum(k.p_wheel_w, 2)} W</div>
        <div class="mr-kpi">vs Liu Fig. 7<b>${zText}</b>${zSub}</div>
        <div class="mr-kpi">Time step<b>${f.time_s.toFixed(3)}<span class="u">s</span></b>frame ${state.frameIdx + 1} / ${c.frames.length}</div>
        <div class="mr-kpi">Particles<b>${fmtInt(f.rendered_particles)}</b>of ${fmtInt(f.total_particles)}</div>
      </div>
      <div class="mr-chips">
        ${ui.chip("Health", k.health_pass ? "pass" : "fail", `${k.health_checks_passed}/${k.health_checks_total}`)}
        ${ui.chip("Housing leaks", k.housing_inside_end === 0 ? "pass" : "fail", String(k.housing_inside_end))}
        ${ui.chip("Guard impulse", guardStatus, `${fmtNum(guardPct, 2)} %`)}
        ${ui.chip("Liu band", bandChipStatus, bandChipVal)}
      </div>`;

    summaryEl.innerHTML = ui.kvTable([
      { group: "Case & steady loads" },
      ["Operating point", `${k.op_id} (\u0394p = ${fmtNum(k.dp_mm, 1)} <span class="u">mm</span>)`],
      ["Pinion power P\u2081", `${fmtNum(k.p_pinion_w, 2)} <span class="u">W</span> (${fmtNum(k.pinion_share_pct, 1)} %)`],
      ["Wheel power P\u2082", `${fmtNum(k.p_wheel_w, 2)} <span class="u">W</span>`],
      ["Liu CFD total", k.liu_cfd_w != null ? `${fmtNum(k.liu_cfd_w, 1)} <span class="u">W</span>` : "\u2014"],
      ["Steady window", `${fmtNum(k.steady_window_s[0], 1)}\u2013${fmtNum(k.steady_window_s[1], 1)} <span class="u">s</span>`],
      ["Cost / VRAM", `${fmtNum(k.gpu_h_per_s, 2)} <span class="u">GPU-h/s</span> \u00b7 ${fmtNum(k.peak_vram_mib, 0)} <span class="u">MiB</span>`],
      { group: "Active frame" },
      ["Speed p99 / max", `${fmtNum(f.speed_p99_m_s, 2)} / ${fmtNum(f.speed_max_m_s, 2)} <span class="u">m/s</span>`],
      ["Pressure p02\u2013p98", `${fmtNum(f.pressure_p02_kpa, 1)} to ${fmtNum(f.pressure_p98_kpa, 1)} <span class="u">kPa</span>`],
      ["Source", `<code>${ui.esc(f.source_file)}</code>`],
    ]) + `<p class="mr-hint" style="margin-top:8px">${ui.esc(k.basis)}</p>`;
  } else {
    const verdictStatus = k.verdict === "agrees_base" ? "pass" : "fail";
    kpisEl.innerHTML = `
      <div class="mr-kpis">
        <div class="mr-kpi">Window flow Q<b>${fmtNum(k.q_ml_s, 2)}<span class="u">mL/s</span></b>exp ${fmtNum(k.q_measured_ml_s, 1)} \u00b1 ${fmtNum(k.q_u_exp_ml_s, 1)}</div>
        <div class="mr-kpi">Disk torque<b>${fmtNum(k.torque_disk_nm, 4)}<span class="u">N\u22c5m</span></b>P ${fmtNum(k.power_disk_w, 2)} W</div>
        <div class="mr-kpi">Time step<b>${f.time_s.toFixed(3)}<span class="u">s</span></b>frame ${state.frameIdx + 1} / ${c.frames.length}</div>
        <div class="mr-kpi">Particles<b>${fmtInt(f.rendered_particles)}</b>of ${fmtInt(f.total_particles)}</div>
      </div>
      <div class="mr-chips">
        ${ui.chip("Housing leaks", k.housing_inside_end === 0 ? "pass" : "fail", String(k.housing_inside_end))}
        ${ui.chip("Guard impulse", "pass", `${fmtNum(k.guard_net_impulse_pct_mgt, 4)} %`)}
        ${ui.chip("Base verdict", verdictStatus, k.verdict)}
      </div>`;

    summaryEl.innerHTML = ui.kvTable([
      { group: "Case & steady loads" },
      ["Benchmark", `M1-035 F047 (\u0394p = ${fmtNum(k.dp_mm, 1)} <span class="u">mm</span>)`],
      ["Q / measured", `${fmtNum(k.q_over_measured_pct, 1)} <span class="u">%</span> (E = ${fmtNum(k.q_error_ml_s, 1)} <span class="u">mL/s</span>)`],
      ["Disk torque", `${fmtNum(k.torque_disk_nm, 4)} \u00b1 ${fmtNum(k.torque_disk_sd_nm, 4)} <span class="u">N\u22c5m</span>`],
      ["Steady window", `${fmtNum(k.steady_window_s[0], 1)}\u2013${fmtNum(k.steady_window_s[1], 1)} <span class="u">s</span>`],
      ["Cost / VRAM", `${fmtNum(k.gpu_h_per_s, 2)} <span class="u">GPU-h/s</span> \u00b7 ${fmtNum(k.peak_vram_mib, 0)} <span class="u">MiB</span>`],
      { group: "Active frame" },
      ["Speed p99 / max", `${fmtNum(f.speed_p99_m_s, 2)} / ${fmtNum(f.speed_max_m_s, 2)} <span class="u">m/s</span>`],
      ["Pressure p02\u2013p98", `${fmtNum(f.pressure_p02_kpa, 1)} to ${fmtNum(f.pressure_p98_kpa, 1)} <span class="u">kPa</span>`],
      ["Source", `<code>${ui.esc(f.source_file)}</code>`],
    ]) + `<p class="mr-hint" style="margin-top:8px">${ui.esc(k.basis)}</p>`;
  }
}

function updateLegend() {
  const c = state.caseObj;
  if (!c) return;
  const b = c.color_bounds;
  const partItems = c.kind === "fzg_cpt"
    ? [["#94a3b8", "Pinion"], ["#64748b", "Wheel"], ["#d97706", "Rest bath", true]]
    : [["#8b95a5", "Smooth disk"], ["#64748b", "Collector tank"], ["#0f766e", "Window", true], ["#d97706", "Rest bath", true]];

  if (state.colorMode === "speed") {
    const hi = Math.max(b.speed_p99_m_s || 1.0, 0.5);
    ctx.setLegend({
      title: "Oil speed [m/s]",
      ramp: SPEED_RAMP,
      labels: ["0", `${fmtNum(hi * 0.5, 1)}`, `\u2265 ${fmtNum(hi, 1)} m/s`],
      items: partItems,
    });
  } else {
    const lim = Math.max(b.pressure_abs_p98_kpa || 5.0, 1.0);
    ctx.setLegend({
      title: "Gauge pressure [kPa]",
      ramp: PRESSURE_RAMP,
      labels: [`\u2212${fmtNum(lim, 1)}`, "0", `+${fmtNum(lim, 1)} kPa`],
      items: partItems,
    });
  }
}

function describePart(info) {
  const c = state.caseObj;
  if (!c || !info) return { title: "Part", rows: [] };
  const f = c.frames[state.frameIdx];
  const k = c.kpis;

  if (info.kind === "housing") {
    const [hx, hy, hz] = info.geom.size_mm;
    return {
      title: "Housing",
      rows: [
        ["Interior X \u00d7 Y \u00d7 Z", `${fmtNum(hx, 1)} \u00d7 ${fmtNum(hy, 1)} \u00d7 ${fmtNum(hz, 1)}`, "mm"],
        ["Rest oil depth", fmtNum(info.geom.fill_height_mm, 1), "mm"],
        ["Particles inside end", String(k.housing_inside_end), ""],
      ],
      note: "Origin is centred on housing midpoint.",
    };
  }

  const b = info.body;
  const angRad = f?.angles_rad?.[b.label] ?? 0;
  const angDeg = ((angRad * 180 / Math.PI) % 360 + 360) % 360;
  const rows = [];

  if (b.kind === "involute_gear" || b.kind === "gear") {
    rows.push(
      ["Teeth / Module", `${b.teeth} / ${fmtNum(b.module_mm ?? 4.5, 2)}`, "mm"],
      ["Tip / Root radius", `${fmtNum(b.tip_radius_mm, 2)} / ${fmtNum(b.root_radius_mm, 2)}`, "mm"],
      ["Face width", fmtNum(b.face_width_mm, 1), "mm"],
      ["Speed", `${fmtNum(b.rpm, 0)}`, "rpm"],
      ["Tip speed v_tip", fmtNum(b.v_tip_m_s, 2), "m/s"],
      ["Angle at t_sim", `${fmtNum(angDeg, 1)}`, "\u00b0"],
    );
    if (k.kind === "fzg_cpt") {
      if (b.label === "pinion") {
        rows.push(
          ["Steady power P\u2081", fmtNum(k.p_pinion_w, 2), "W"],
          ["Steady torque T\u2081", fmtNum(k.torque_pinion_nm, 4), "N\u22c5m"],
        );
      } else if (b.label === "wheel") {
        rows.push(
          ["Steady power P\u2082", fmtNum(k.p_wheel_w, 2), "W"],
          ["Steady torque T\u2082", fmtNum(k.torque_wheel_nm, 4), "N\u22c5m"],
        );
      }
    }
  } else if (b.kind === "cylinder") {
    rows.push(
      ["Radius / Width", `${fmtNum(b.radius_mm, 2)} / ${fmtNum(b.length_mm, 1)}`, "mm"],
      ["Speed", fmtNum(b.rpm, 0), "rpm"],
      ["Rim speed v_tip", fmtNum(b.v_tip_m_s, 2), "m/s"],
      ["Angle at t_sim", fmtNum(angDeg, 1), "\u00b0"],
    );
    if (k.torque_disk_nm != null) {
      rows.push(
        ["Steady torque", fmtNum(k.torque_disk_nm, 4), "N\u22c5m"],
        ["Steady power", fmtNum(k.power_disk_w, 2), "W"],
      );
    }
  } else if (b.kind === "box") {
    const [bx, by, bz] = b.size_mm;
    rows.push(
      ["Box X \u00d7 Y \u00d7 Z", `${fmtNum(bx, 1)} \u00d7 ${fmtNum(by, 1)} \u00d7 ${fmtNum(bz, 1)}`, "mm"],
      ["Window flow Q", fmtNum(k.q_ml_s, 2), "mL/s"],
    );
  }

  const title = b.label.replace(/_/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());
  return { title, rows, note: "LLM-built, not expert-reviewed." };
}

async function selectCase(caseId) {
  if (!state.manifest) return;
  const c = state.manifest.cases.find((x) => x.id === caseId) || state.manifest.cases[0];
  if (!c) return;
  if (state.playing) setPlaying(false);

  state.caseObj = c;
  state.frameIdx = Math.max(0, c.frames.length - 1); // land on latest steady snapshot first
  caseSelect.input.value = c.id;

  frameSlider.input.min = "0";
  frameSlider.input.max = String(Math.max(0, c.frames.length - 1));
  frameSlider.set(state.frameIdx, false);

  updateViewsForCase(c);
  buildCaseGeometry(c);
  updateLegend();
  ctx.setView("iso");
  viewSeg.set("iso");

  await showFrame(state.frameIdx);
}

async function init() {
  ctx.progress(-1, "Loading manifest\u2026");
  try {
    const res = await fetch(MANIFEST_URL);
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${MANIFEST_URL}`);
    const manifest = await res.json();
    if (!manifest.cases || !manifest.cases.length) {
      throw new Error("Manifest contains no cases.");
    }
    state.manifest = manifest;

    caseSelect.input.innerHTML = manifest.cases
      .map((c) => `<option value="${ui.esc(c.id)}">${ui.esc(c.label)}</option>`)
      .join("");

    const urlParam = new URLSearchParams(location.search).get("case");
    const initialId =
      (urlParam && manifest.cases.some((c) => c.id === urlParam) && urlParam) ||
      manifest.default_case ||
      manifest.cases[0].id;

    await selectCase(initialId);
  } catch (err) {
    ctx.fail(`Could not load 3D viewer data: ${err?.message || err}`);
  }
}

init();
