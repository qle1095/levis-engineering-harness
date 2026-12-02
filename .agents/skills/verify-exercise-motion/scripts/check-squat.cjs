// Run from the exercise app with node --import tsx. See references/lumi-squat.md.
const assert = require("node:assert/strict");
const path = require("node:path");
const { createRequire } = require("node:module");

const arms = ["hand_l", "hand_r", "forearm_l", "forearm_r"];
const thighs = ["thigh_l", "thigh_r"];

function recordingCanvas(segments, Matrix4) {
  const names = new Map(Object.entries(segments).map(([name, mesh]) => [mesh.indices, name]));
  const draws = new Map();
  const bound = {};
  const uniforms = {};
  const gl = new Proxy({
    createProgram: () => ({}), createTexture: () => ({}), createShader: () => ({}), createBuffer: () => ({}),
    getShaderParameter: () => true, getProgramParameter: () => true, getError: () => "NO_ERROR",
    getExtension: () => null, getUniformLocation: (_, name) => name, getAttribLocation: (_, name) => name,
    bindBuffer(target, buffer) { bound[target] = buffer; },
    bufferData(target, data) { bound[target].data = data; },
    uniformMatrix4fv(name, _, matrix) { uniforms[name] = new Matrix4().fromArray(matrix); },
    uniform3f(name, ...values) { uniforms[name] = values; },
    drawElements() {
      const name = names.get(bound.ELEMENT_ARRAY_BUFFER.data);
      if (name) draws.set(name, { model: uniforms.uModel, swell: uniforms.uSwell });
    },
  }, {
    get(target, key) {
      if (key in target) return target[key];
      return /^[A-Z_]+$/.test(key) ? key : () => {};
    },
  });
  return { draws, canvas: { getContext: () => gl, clientWidth: 128, clientHeight: 180 } };
}

function updateThigh(geometry, mesh, weights, swell) {
  const dst = geometry.attributes.position.array;
  assert(swell?.length === 3 && swell.every(Number.isFinite), "Missing contraction uniforms");
  assert(weights?.length === dst.length && mesh.normals.length === dst.length, "Invalid deformation data");
  for (let i = 0; i < dst.length; i += 3) {
    const displacement = weights[i] * swell[0] + weights[i + 1] * swell[1] + weights[i + 2] * swell[2];
    assert(Number.isFinite(displacement), "Invalid muscle displacement");
    for (let axis = i; axis < i + 3; axis++) {
      dst[axis] = mesh.positions[axis] + mesh.normals[axis] * displacement;
    }
  }
  geometry.boundsTree.refit();
  geometry.computeBoundingBox();
}

function run() {
  const [frequency = "120", option, ...rest] = process.argv.slice(2);
  const hz = Number(frequency);
  assert(Number.isSafeInteger(hz) && hz > 0 && (!option || option === "--distance") && !rest.length,
    "Usage: node --import tsx check-squat.cjs [positive-Hz] [--distance]");
  assert(process.env.MOTION_PROBE_DEPS, "Set MOTION_PROBE_DEPS to the probe dependency directory");
  const deps = createRequire(path.resolve(process.env.MOTION_PROBE_DEPS, "package.json"));
  const { createCanvas, Path2D, ImageData } = deps("@napi-rs/canvas");
  const { BufferAttribute, BufferGeometry, Matrix4 } = deps("three");
  const { MeshBVH } = deps("three-mesh-bvh");
  Object.assign(globalThis, { Path2D, ImageData, window: { devicePixelRatio: 1 }, document: { createElement: () => createCanvas(1, 1) } });
  const source = name => require(path.resolve("src/ui/body", name));
  const { solve } = source("kinematics.ts");
  const { squat } = source("poses/squat.ts");
  const { loopSeconds, poseAt, contractionModel } = source("timeline.ts");
  const { getOrbitAnatomy } = source("orbit/anatomy.ts");
  const { createOrbitRenderer } = source("orbit/renderer.ts");
  const visual = squat({ load: "none" });
  const duration = loopSeconds(visual);
  assert(Number.isFinite(duration) && duration > 0, "Invalid squat duration");
  const steps = Math.ceil(duration * hz);
  const highlight = { quads: "primary", glutes: "primary", adductors: "secondary" };
  const palette = { skin: "#aaa", muscle: "#bbb", detail: "#888", primary: "#f80", secondary: "#fa6", rim: "#fff", rimWidth: 1.5 };
  let failed = false;

  for (const build of ["male", "female"]) {
    const anatomy = getOrbitAnatomy(build);
    const { canvas, draws } = recordingCanvas(anatomy.segments, Matrix4);
    const renderer = createOrbitRenderer(canvas, build, highlight, palette);
    assert(renderer, "Could not initialize production renderer");
    const contraction = contractionModel(visual, build);
    for (const arm of arms) {
      assert(!anatomy.work[arm]?.some(weight => weight !== 0), "Arm deformation requires an updated probe for " + arm);
    }
    const geometry = {};
    const pairs = new Map();
    let closest = Infinity;
    let checks = 0;

    for (const name of [...arms, ...thighs]) {
      const mesh = anatomy.segments[name];
      assert(mesh?.indices.length && mesh.positions.length && mesh.positions.every(Number.isFinite), "Invalid mesh for " + name);
      const body = new BufferGeometry();
      body.setAttribute("position", new BufferAttribute(mesh.positions.slice(), 3));
      body.setIndex(new BufferAttribute(mesh.indices.slice(), 1));
      body.boundsTree = new MeshBVH(body);
      geometry[name] = body;
    }

    for (let frame = 0; frame <= steps; frame++) {
      const time = duration * frame / steps;
      draws.clear();
      renderer.draw(solve(visual.view, poseAt(visual, time), build), 0, 0, contraction);
      for (const name of [...arms, ...thighs]) {
        const model = draws.get(name)?.model;
        assert(model?.elements.every(Number.isFinite) && Math.abs(model.determinant()) > 1e-8, "Missing or invalid draw for " + name);
      }
      for (const thigh of thighs) {
        const body = geometry[thigh];
        const draw = draws.get(thigh);
        updateThigh(body, anatomy.segments[thigh], anatomy.work[thigh], draw.swell);
        const inverse = draw.model.clone().invert();
        for (const arm of arms) {
          const local = inverse.clone().multiply(draws.get(arm).model);
          checks++;
          if (body.boundsTree.intersectsGeometry(geometry[arm], local)) {
            const pair = arm + " / " + thigh;
            if (!pairs.has(pair)) pairs.set(pair, { count: 0, first: time });
            pairs.get(pair).count++;
          } else if (option) {
            const hit = body.boundsTree.closestPointToGeometry(geometry[arm], local, {}, {}, 0, closest);
            if (hit) closest = Math.min(closest, hit.distance);
          }
        }
      }
    }
    console.log(build + ": " + (steps + 1) + " poses, " + checks + " pair checks, " + pairs.size + " crossing pairs");
    for (const [pair, hit] of pairs) console.log("  " + pair + ": " + hit.count + " poses, first at " + hit.first.toFixed(3) + " s");
    if (option && !pairs.size) {
      assert(Number.isFinite(closest), "Missing closest-triangle distance");
      console.log("  minimum surface gap " + closest.toFixed(4) + " rig units");
    }
    failed ||= pairs.size > 0;
    renderer.dispose();
  }
  return failed ? 1 : 0;
}

try {
  process.exitCode = run();
} catch (error) {
  console.error(error.message);
  process.exitCode = 2;
}
