# Run the Lumi squat surface check

Run this from the root of a my-wellness-coach checkout containing the anatomical squat. It needs the application's installed dependencies (including tsx) and Node. The example uses the Codex skills directory. A harness-only installation can set SKILL_DIR to the checked-out skill folder instead. Install the three verification libraries into a separate tool directory once. This leaves the application manifest and lockfile untouched.

```sh
SKILL_DIR="${CODEX_HOME:-$HOME/.codex}/skills/verify-exercise-motion"
export MOTION_PROBE_DEPS="$(mktemp -d)"
npm install --prefix "$MOTION_PROBE_DEPS" --no-save --no-package-lock @napi-rs/canvas@1.2.0 three@0.187.0 three-mesh-bvh@0.9.18
node --import tsx "$SKILL_DIR/scripts/check-squat.cjs" 120
node --import tsx "$SKILL_DIR/scripts/check-squat.cjs" 240 --distance
```

Reuse MOTION_PROBE_DEPS for both revisions. In separate checkouts compare the polished, uncorrected squat at `c02ceb6f` and the collision implementation at `92418d06`. At 120 Hz the first revision exhibits hand crossings on both builds and forearm crossings on the female build. The second passes. At 240 Hz its measured minimum surface gap is about 6.23 male and 5.14 female rig units. These are reproduction values for those revisions, not design targets.

The probe uses native canvas to load the application's actual artwork. A recording WebGL sink captures each drawn segment's model matrix and the muscle-contraction uniforms. It reproduces the vertex shader's displacement and transforms both meshes into the same space. An independent bounding-volume hierarchy then checks triangle intersections for four hand/forearm segments against two thighs.

Exit 0 means the sweep completed without a sampled surface crossing. Exit 1 reports a crossing with its segment pair and first sampled time. Exit 2 indicates setup failure, incompatible renderer data or invalid input. A setup failure does not reproduce the bug.

This adapter targets the bodyweight squat's renderer and vertex shader. Recheck the adapter when those change. Continuous-time penetration between samples, full containment without a surface crossing, GPU shading, control behavior and visual quality need separate evidence. For a solver change, also run the application's `tests/ui/body-orbit-arm-clearance.test.ts` and inspect a real playing figure.

For the original hero reference in a local dev session with the acting-as switch enabled, open `/fitness/stage?ids=bodyweight_squat&build=female`. Switch to `build=male` or add `&still=1` for the held peak. For the interactive 3D option, open Bodyweight squat in the exercise sheet and select **Rotate in 3D**. Check timer-driven pause in the workout player itself.
