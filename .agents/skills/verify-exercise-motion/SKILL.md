---
name: verify-exercise-motion
description: Create, extend or review rotatable anatomical exercise animations, from an exercise definition and authored key poses to a working in-app figure. Use for 3D exercise fidelity, muscle highlighting, playback, or limb clipping that needs verification across the rep.
---

# Create and verify exercise motion

Start with one exercise and the screen where a customer encounters it. Use the applicable steps for the requested change.

## Establish the reference

Capture the current figure in the exercise detail or workout player. Record the body build, rep phase, primary and assisting muscles, and visible target maps. Compare the candidate beside this reference at the same phase, scale and phone viewport. A standalone renderer is useful for diagnosing geometry. Recheck the result through the product component.

## Create an exercise animation

Look up the exercise ID, its movement family, equipment, cues, primary muscles and assisting muscles. Reuse an approved pose entry where one exists. For a new movement, author the start, peak and return on the family rig with the intended timing, holds and left/right sequence. Anchor planted feet and establish the hand grip or other intentional contacts before interpolating between poses. Compare with the closest approved family example when the exercise has no existing illustration.

Model held equipment at the grip in hand coordinates. Derive the visible and collision geometry from the same prop dimensions. Build the exercise-specific 3D joint transforms from the authored movement, resolving foreshortened limbs into depth and preserving bone lengths. A front-view illustration may briefly shorten and flip a limb as it points toward the viewer. Preserve its endpoints, timing and holds, then interpolate the joint through depth and check the grip trajectory for a mid-stroke jump. Bind the muscle artwork and contraction to the working side. Register the exercise by ID and expose the rotatable figure through the exercise detail and workout player with its existing muscle maps and fallback. Verify that the normal entry point actually resolves the animated exercise and plays both halves of an alternating rep.

## Preserve the movement and artwork

Drive the 3D figure from the authored pose timeline. Reuse the existing build proportions, contours, palette and muscle definitions. Give anatomical segments volume so rotation changes their silhouettes and occlusion. Where one highlighted muscle crosses two authored views, give it one continuous outline on the surface. Drive contraction from that same region with a smooth falloff. If a border breaks up at peak effort, compare the identical frame with contraction disabled to isolate deformation from texture errors.

## Handle contact when limbs clip

Identify the moving surfaces, obstacles, and any intentional contacts first. Reproduce the intersection on the original rep. For reusable clearance, derive inexpensive collision volumes from each build's geometry, including fingertips and the extra volume of contracting muscles. Resolve contact from the current pose. Preserve attachments, bone lengths and the authored movement outside the approach to contact. Use the same corrected transforms for playback, stills, scrubbing and camera framing.

Exercise the solver separately with a tip grazing an obstacle, the middle of a forearm crossing it, and an obstacle moving across the arm from either side. Check successive positions for snapping and unnecessary displacement. Define the fallback for a physically unreachable correction and test it.

## Prove the result

- **Geometry.** Apply an independent check to the triangles, transforms and deformation used for drawing. Sweep the full loop, including the seam, checking both sides against every relevant obstacle on each supported build. Run the same probe before and after. Record the first failing time and pair, then repeat the corrected run at a higher sample rate and report the smallest gap in rig units. The [Lumi squat procedure](references/lumi-squat.md) includes a runnable probe and known red/green revisions. For another rig, adapt the acquisition and deformation steps to its renderer.
- **Motion.** Inspect the stand, entry into contact, release, deepest pose and return while playing and stepping. Check limb attachment, change in correction between samples, and whether a conservative collider visibly pushes a clear limb out. A zero-intersection count alone can reward a bad pose.
- **Appearance and controls.** Rotate through front, profile, rear and oblique views at the target size. Check the active muscles, outline, joint seams and feet on both builds. In the actual exercise screen, try rotation during playback, pause on a frame and resume. Check reduced-motion startup, deliberate Play, and the workout timer's authority to pause when applicable.

Deliver the interactive exercise alongside representative frames. Report the builds, exercise, angles or sampled phases actually checked, the observed results, and whether the change is a local preview or a release. Scope claims to the exercised motions.
