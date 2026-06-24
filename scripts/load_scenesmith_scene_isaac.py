#!/usr/bin/env python3
"""Load a SceneSmith USD scene export in Isaac Sim / Isaac Lab.

Examples (run with the Isaac Lab Python):

    # List scenes discoverable in the default dataset dir
    $ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py --list

    # Load a scene by name from the SceneSmith dataset, keep the GUI open ~10 min
    $ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
        --scene scene_000 --sim-seconds 600

    # Load an explicit scene directory or a raw USD file
    $ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
        --scene-dir /path/to/scenesmith/dataset/scene_047
    $ISAAC_PYTHON -u scripts/load_scenesmith_scene_isaac.py \
        --usd /path/to/scene_scene_000.usda --headless
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import traceback


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def parse_args() -> argparse.Namespace:
    help_requested = any(arg in ("-h", "--help") for arg in sys.argv[1:])
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)

    selector = parser.add_argument_group("scene selection (choose one)")
    selector.add_argument("--scene", help="Scene name under --dataset-dir (e.g. scene_000).")
    selector.add_argument("--scene-dir", help="Path to a SceneSmith scene directory.")
    selector.add_argument("--usd", help="Path to a root scene_*.usda stage directly.")

    from scenesmith_isaac.dataset import DEFAULT_DATASET_DIR

    parser.add_argument(
        "--dataset-dir",
        default=str(DEFAULT_DATASET_DIR),
        help="Dataset directory to search for --scene / --list (default: %(default)s).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List discoverable scenes in --dataset-dir and exit (no Isaac launch).",
    )

    parser.add_argument(
        "--sim-seconds", type=float, default=5.0,
        help="Duration to step. In --interactive mode this is the initial settle time.",
    )
    parser.add_argument("--sim-dt", type=float, default=1.0 / 60.0, help="Physics timestep.")
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Keep the GUI open and stepping so you can mouse-drag bodies "
             "(Shift + Left-click + drag) to apply forces. Implies a non-headless run.",
    )
    parser.add_argument("--no-ground", action="store_true", help="Do not add Isaac's ground plane.")
    parser.add_argument(
        "--collision",
        choices=("keep", "mesh", "convexHull", "convexDecomposition"),
        default="keep",
        help="'keep' uses the physics baked into the USD; otherwise re-apply to all meshes.",
    )
    parser.add_argument(
        "--keep-usd-physics-scene",
        action="store_true",
        help="Keep any PhysicsScene prims referenced from the USD (default: defer to Isaac Lab).",
    )
    parser.add_argument(
        "--camera-eye", type=float, nargs=3, default=None, metavar=("X", "Y", "Z"),
        help="Viewer camera eye position (defaults to scene bounds).",
    )
    parser.add_argument(
        "--camera-target", type=float, nargs=3, default=None, metavar=("X", "Y", "Z"),
        help="Viewer camera target position (defaults to scene bounds).",
    )

    if help_requested:
        parser.add_argument("--headless", action="store_true", help="Run without the Isaac GUI.")
        parser.add_argument("--device", default="cuda:0", help="Isaac simulation device.")
        parser.print_help()
        raise SystemExit(0)

    try:
        from isaaclab.app import AppLauncher
    except ModuleNotFoundError:
        # Keep --list / --help usable outside Isaac Lab.
        parser.add_argument("--headless", action="store_true", help="Run without the Isaac GUI.")
        parser.add_argument("--device", default="cuda:0", help="Isaac simulation device.")
    else:
        AppLauncher.add_app_launcher_args(parser)
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    from scenesmith_isaac.dataset import discover_scenes, resolve_scene

    # --list works without Isaac Lab installed.
    if args.list:
        scenes = discover_scenes(args.dataset_dir)
        if not scenes:
            print(f"No scenes with a USD export found under {args.dataset_dir}")
            return
        print(f"Scenes under {args.dataset_dir}:")
        for scene in scenes:
            print(f"  {scene.name:<16} {scene.usd_path}")
        return

    if not (args.scene or args.scene_dir or args.usd):
        raise SystemExit("Specify one of --scene, --scene-dir, or --usd (or use --list).")

    if args.interactive and getattr(args, "headless", False):
        raise SystemExit("--interactive needs the GUI; drop --headless.")

    scene = resolve_scene(
        scene=args.scene,
        scene_dir=args.scene_dir,
        usd=args.usd,
        dataset_dir=args.dataset_dir,
    )
    print(f"[scenesmith-isaac] resolved scene '{scene.name}' -> {scene.usd_path}", flush=True)

    try:
        from isaaclab.app import AppLauncher
    except ModuleNotFoundError as exc:
        raise SystemExit(
            "Isaac Lab is not importable. Run this script from an Isaac Lab environment "
            "(e.g. `./isaaclab.sh -p scripts/load_scenesmith_scene_isaac.py ...`)."
        ) from exc

    app_launcher = AppLauncher(args)
    simulation_app = app_launcher.app

    try:
        from scenesmith_isaac.isaac_load import load_scenesmith_scene

        load_scenesmith_scene(
            scene.usd_path,
            scene_name=scene.name,
            sim_seconds=args.sim_seconds,
            sim_dt=args.sim_dt,
            device=args.device,
            add_ground=not args.no_ground,
            render=not args.headless,
            camera_eye=tuple(args.camera_eye) if args.camera_eye is not None else None,
            camera_target=tuple(args.camera_target) if args.camera_target is not None else None,
            collision_override=args.collision,
            keep_usd_physics_scene=args.keep_usd_physics_scene,
            interactive=args.interactive,
            simulation_app=simulation_app,
        )
    except BaseException:
        if args.headless:
            traceback.print_exc()
            print("[scenesmith-isaac] headless run failed; exiting without Isaac shutdown wait", flush=True)
            os._exit(1)
        raise
    else:
        if args.headless:
            print("[scenesmith-isaac] headless run complete; exiting without Isaac shutdown wait", flush=True)
            os._exit(0)

    if not args.headless:
        print("[scenesmith-isaac] closing Isaac SimulationApp", flush=True)
        simulation_app.close(wait_for_replicator=False)


if __name__ == "__main__":
    main()
