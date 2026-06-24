# scenesmith_isaac

Load **SceneSmith** generated scenes in **Isaac Sim / Isaac Lab**.

SceneSmith produces simulation-ready indoor scenes whose USD export (via the
SceneSmith repo's `scripts/export_scene_to_mujoco.py ... --usd`) is a single,
self-contained, **physics-baked** stage (Z-up, meters): geometry, materials,
rigid bodies, colliders and friction are all in the USD. This package is the
thin Isaac-side glue that references that USD into an Isaac Lab stage, adds a
ground plane + light, frames the camera, and steps the simulation.

It mirrors the structure and Isaac Lab conventions of `sage_isaac` (AppLauncher
→ `SimulationContext` → `pxr` USD references), but is simpler: there is **no
manifest and no per-object placement** because the scene already lives in one
self-contained USD.

## Layout

```
scenesmith_isaac/
├── README.md
├── pyproject.toml
├── scenesmith_isaac/
│   ├── __init__.py
│   ├── dataset.py        # discover scenes + resolve the root USD stage
│   └── isaac_load.py     # reference the USD into Isaac Lab and step physics
└── scripts/
    └── load_scenesmith_scene_isaac.py   # CLI entry point (run with Isaac Lab Python)
```

## Prerequisites

- A working **Isaac Lab** install (provides `isaaclab`, `isaaclab_assets`,
  `torch`, and `pxr`). These are *not* declared as pip deps here, by design.
- SceneSmith scenes that have already been exported to USD. Each scene ships its
  USD at `<scene>/mujoco/usd/scene_scene_<name>.usda`. By default the loader
  looks in `../scenesmith/dataset/`, but you can point `--dataset-dir` anywhere
  (see [Dataset](#dataset)).

## Dataset

Example scenes are published on Hugging Face:
[`nepfaff/scenesmith-example-scenes`](https://huggingface.co/datasets/nepfaff/scenesmith-example-scenes).
Each scene is an individual `.tar` archive grouped by subset (`Room`, `House`,
and several ablation subsets). Every scene already contains the `mujoco/usd/`
export this loader needs — **no re-export or Isaac fix required**.

> Subsets are Apache-2.0 **except `NotGenerated`** (HSSD assets, CC BY-NC 4.0 —
> non-commercial). The `Room` and `House` subsets are the full method.

Install the Hugging Face CLI first (any env is fine — this is independent of
Isaac Lab). The CLI is the `hf` command (the older `huggingface-cli` is
deprecated):

```bash
pip install -U "huggingface_hub[cli]"
hf --version   # sanity check
```

### Download + extract a single scene

```bash
# Download into ./dataset/, then extract into the layout the loader expects:
#   dataset/<scene_name>/mujoco/usd/scene_scene_<name>.usda
hf download nepfaff/scenesmith-example-scenes Room/scene_042.tar \
    --repo-type dataset --local-dir dataset_download

mkdir -p dataset/scene_042
tar -xf dataset_download/Room/scene_042.tar -C dataset/scene_042
```

### Download + extract a whole subset

```bash
# All room-level scenes from the full method
hf download nepfaff/scenesmith-example-scenes --include "Room/*" \
    --repo-type dataset --local-dir dataset_download

# Extract each archive into dataset/<scene_name>/...
for f in dataset_download/Room/*.tar; do
  name=$(basename "$f" .tar)
  mkdir -p "dataset/$name" && tar -xf "$f" -C "dataset/$name"
done
```

Then point the loader at the extracted directory (it discovers any scene that
has a `mujoco/usd/` export):

```bash
$ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
    --dataset-dir dataset --list
$ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
    --dataset-dir dataset --scene scene_042 --sim-seconds 600
```

> Tip: the full dataset is ~1.13 TB across 1,284 scenes, so prefer downloading a
> single scene or a single subset with `--include` rather than the whole repo.

## Usage

All commands run with the **Isaac Lab Python** (shown as `$ISAAC_PYTHON`; e.g.
`./isaaclab.sh -p ...` or the Isaac Lab conda env's `python`).

```bash
cd scenesmith_isaac

# 1. List the scenes that have a USD export (works without Isaac installed)
$ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py --list

# 2. Load a scene by name from the default dataset dir, keep the GUI open ~10 min
$ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
    --scene scene_000 --sim-seconds 600

# 3. Load an explicit scene directory
$ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
    --scene-dir ../scenesmith/dataset/scene_047 --sim-seconds 600

# 4. Load a raw USD file headless (e.g. for CI / batch checks)
$ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
    --usd ../scenesmith/dataset/scene_000/mujoco/usd/scene_scene_000.usda \
    --headless --sim-seconds 2

# 5. Interactive session: drag objects with the mouse to apply forces
$ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
    --scene scene_000 --interactive
```

### Interacting with objects (mouse forces)

With `--interactive` the GUI stays open and the sim keeps stepping until you
close the window, so you can play with physics directly:

- **`Shift` + `Left-click` + drag** on a body → applies a force ("push/grab").
- Works on **manipulands** (free rigid bodies) and on the links of
  **articulated objects** (drag a drawer to slide it, a door to swing it).
- **Static** furniture and walls don't move — the Isaac fix demoted them to pure
  colliders (no `RigidBodyAPI`), which is intended.
- `Space` pauses/resumes; the standard Isaac viewport navigation (Alt+drag to
  orbit, scroll to zoom) works as usual.

> How to tell which objects are draggable: dynamic ones have `PhysicsRigidBodyAPI`
> and articulated ones have `PhysicsArticulationRootAPI` +
> `PhysicsRevoluteJoint`/`PhysicsPrismaticJoint` in `mujoco/usd/Payload/Physics.usda`.

> **Why interactive runs physics on CPU:** mouse force-drag applies forces via the
> CPU PhysX API (`addForce`/`addTorque`), which PhysX forbids once the GPU pipeline
> enables the direct-GPU API (you'd see `eENABLE_DIRECT_GPU_API` errors and nothing
> would move). So `--interactive` automatically switches the **physics** device to
> `cpu` (rendering stays on the GPU). For this scene size that's plenty fast.

### Key options

| Flag | Default | Purpose |
|------|---------|---------|
| `--scene NAME` / `--scene-dir DIR` / `--usd FILE` | — | Scene selector (choose one) |
| `--dataset-dir DIR` | `../scenesmith/dataset` | Where `--scene` / `--list` look |
| `--interactive` | off | Keep the GUI open + stepping for mouse force-drag (needs GUI) |
| `--sim-seconds` | `5.0` | Sim duration to step (initial settle time when `--interactive`) |
| `--sim-dt` | `1/60` | Physics timestep |
| `--no-ground` | off | Skip Isaac's ground plane (the room already has a floor) |
| `--collision` | `keep` | `keep` uses the USD's baked physics; or re-apply `mesh` / `convexHull` / `convexDecomposition` to every mesh |
| `--keep-usd-physics-scene` | off | Keep referenced PhysicsScene prims instead of deferring to Isaac Lab's |
| `--headless` / `--device` | GUI / `cuda:0` | Standard Isaac Lab AppLauncher flags |

## How it works

1. The CLI resolves the scene to its root `scene_*.usda` (see `dataset.py`).
2. `AppLauncher(args)` starts Omniverse Kit; only afterwards are `isaaclab`
   modules imported.
3. `load_scenesmith_scene` creates a `SimulationContext`, spawns a ground plane
   and dome light, then references the USD's `defaultPrim` under `/World/<scene>`.
4. The export keeps PhysX **bodies/colliders** under that `defaultPrim` (so they
   come in with the reference) while its global `PhysicsScene` sits as a sibling
   that is *not* referenced — Isaac Lab's `SimulationContext` supplies that
   instead. (Any nested `PhysicsScene` prims are deactivated defensively unless
   `--keep-usd-physics-scene` is set.)
5. The camera is auto-framed from the scene bounds, then the sim is
   `reset()` / `play()` / `step()`-ed.

## Notes

- The SceneSmith USD is **Z-up, metersPerUnit=1**, matching Isaac Lab's default
  stage, so no unit/axis conversion is needed.
- Physics fidelity depends on the export; SceneSmith flags MuJoCo/USD/Isaac
  export as experimental. If objects interpenetrate or fall through the floor,
  try `--collision convexDecomposition` (dynamic objects) or `--no-ground`.
