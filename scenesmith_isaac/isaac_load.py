"""Isaac Lab loader for SceneSmith USD scene exports.

The SceneSmith USD export is a single self-contained, physics-baked stage
(Z-up, meters). Loading it is therefore much simpler than a per-object layout:
we reference the root USD's ``defaultPrim`` into the Isaac Lab stage, add a
ground plane + dome light, frame the camera, then step the simulation.

The exported root stage keeps PhysX *bodies and colliders* under its
``defaultPrim`` (so they come in with the reference) while leaving the global
``PhysicsScene`` as a sibling prim that is *not* referenced. Isaac Lab's
``SimulationContext`` provides that global physics scene instead, which is
exactly what we want.

The caller must create the Isaac Lab ``AppLauncher`` (and thereby start the
Omniverse Kit app) BEFORE importing this module, because ``isaaclab`` modules
are only importable once the app is running.
"""

from __future__ import annotations

from pathlib import Path


def _log(message: str) -> None:
    print(f"[scenesmith-isaac] {message}", flush=True)


def _spawn_usd_reference(stage, prim_path: str, usd_path: Path):
    """Reference a self-contained USD (its defaultPrim) under ``prim_path``."""
    from pxr import UsdGeom

    if not usd_path.exists():
        raise FileNotFoundError(f"USD path does not exist: {usd_path}")

    xform = UsdGeom.Xform.Define(stage, prim_path)
    prim = xform.GetPrim()
    # No target prim -> references the file's defaultPrim (the scene Xform).
    prim.GetReferences().AddReference(str(usd_path))
    return prim


def _deactivate_nested_physics_scenes(stage, root_path: str) -> int:
    """Deactivate any ``PhysicsScene`` prims inside the referenced subtree.

    Defensive: the SceneSmith export normally keeps its global PhysicsScene as a
    sibling of the defaultPrim (so it is not referenced in), but older exports
    may differ. Isaac Lab's SimulationContext owns the authoritative scene.
    """
    from pxr import Usd, UsdPhysics

    root = stage.GetPrimAtPath(root_path)
    if not root.IsValid():
        return 0

    count = 0
    for prim in Usd.PrimRange(root):
        if prim.IsA(UsdPhysics.Scene):
            prim.SetActive(False)
            count += 1
    return count


def _apply_collision_to_subtree(stage, root_path: str, mode: str) -> int:
    """Re-apply a collision approximation to every mesh in the subtree.

    Only used when the caller wants to override the physics baked into the USD
    (``collision_override`` other than ``"keep"``).
    """
    from pxr import Usd, UsdGeom, UsdPhysics

    try:
        from pxr import PhysxSchema
    except ImportError:
        PhysxSchema = None

    approximation_by_mode = {
        "mesh": UsdPhysics.Tokens.none,
        "convexHull": UsdPhysics.Tokens.convexHull,
        "convexDecomposition": UsdPhysics.Tokens.convexDecomposition,
    }
    if mode not in approximation_by_mode:
        raise ValueError(
            f"Unsupported collision mode {mode!r}; "
            f"expected one of {sorted(['keep', *approximation_by_mode])}"
        )

    root = stage.GetPrimAtPath(root_path)
    if not root.IsValid():
        raise ValueError(f"Cannot apply collision; prim does not exist: {root_path}")

    mesh_count = 0
    for prim in Usd.PrimRange(root):
        if not prim.IsA(UsdGeom.Mesh):
            continue
        collision_api = UsdPhysics.CollisionAPI.Apply(prim)
        collision_api.CreateCollisionEnabledAttr(True)
        mesh_collision_api = UsdPhysics.MeshCollisionAPI.Apply(prim)
        mesh_collision_api.GetApproximationAttr().Set(approximation_by_mode[mode])
        if PhysxSchema is not None:
            PhysxSchema.PhysxCollisionAPI.Apply(prim)
        mesh_count += 1
    return mesh_count


def _compute_camera_from_bounds(
    stage, root_path: str
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Auto-frame a Z-up scene from its world-space bounding box."""
    from pxr import Usd, UsdGeom

    prim = stage.GetPrimAtPath(root_path)
    bbox_cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        [UsdGeom.Tokens.default_, UsdGeom.Tokens.render],
        useExtentsHint=True,
    )
    bound = bbox_cache.ComputeWorldBound(prim).ComputeAlignedRange()
    center = bound.GetMidpoint()
    size = bound.GetSize()
    radius = max(float(size[0]), float(size[1]), float(size[2]), 1.0)
    target = (float(center[0]), float(center[1]), float(center[2]))
    eye = (
        float(center[0] + radius * 1.4),
        float(center[1] - radius * 1.4),
        float(center[2] + radius * 0.9),
    )
    return eye, target


def load_scenesmith_scene(
    usd_path: str | Path,
    *,
    scene_name: str = "scene",
    sim_seconds: float = 5.0,
    sim_dt: float = 1.0 / 60.0,
    device: str = "cuda:0",
    add_ground: bool = True,
    render: bool = True,
    camera_eye: tuple[float, float, float] | None = None,
    camera_target: tuple[float, float, float] | None = None,
    collision_override: str = "keep",
    keep_usd_physics_scene: bool = False,
    interactive: bool = False,
    simulation_app=None,
) -> None:
    """Load a SceneSmith USD export into Isaac Lab and step the simulation.

    Args:
        usd_path: Root ``scene_*.usda`` stage produced by the SceneSmith exporter.
        scene_name: Label used for the ``/World/<scene_name>`` prim and logs.
        sim_seconds: In interactive mode, the initial "settle" duration before
            handing control to you; otherwise the total duration to step.
        sim_dt: Physics timestep.
        device: Isaac simulation device (e.g. ``cuda:0`` or ``cpu``).
        add_ground: Spawn Isaac Lab's ground plane at z=0.
        render: Render each step (set False for headless throughput).
        camera_eye/camera_target: Viewer camera; auto-framed from bounds if None.
        collision_override: ``"keep"`` uses the USD's baked physics; otherwise
            re-apply ``mesh`` / ``convexHull`` / ``convexDecomposition`` to all meshes.
        keep_usd_physics_scene: Keep any PhysicsScene prims that came in via the
            reference (default deactivates them in favour of Isaac Lab's).
        interactive: Keep the GUI open and stepping until the window is closed,
            so you can mouse-drag dynamic bodies (Shift + Left-click + drag) to
            apply forces. Requires a non-headless run.
        simulation_app: The Isaac ``SimulationApp`` handle (from ``AppLauncher``);
            required for ``interactive`` so the loop can detect window close.
    """
    import isaaclab.sim as sim_utils
    from isaaclab.sim import SimulationCfg, SimulationContext

    usd_path = Path(usd_path).expanduser().resolve()
    if not usd_path.is_file():
        raise FileNotFoundError(f"USD file does not exist: {usd_path}")

    prim_path = f"/World/{_sanitize(scene_name)}"

    # Mouse force-drag (omni.physx.supportui) applies forces via the CPU PhysX API
    # (addForce/addTorque), which is illegal once the GPU pipeline enables the
    # direct-GPU API. So interactive sessions must run physics on CPU.
    if interactive and str(device).startswith("cuda"):
        _log(
            f"interactive mode: forcing physics device 'cpu' (was {device!r}) so mouse "
            "force-drag works; rendering still uses the GPU"
        )
        device = "cpu"

    _log(f"creating SimulationContext on {device} (dt={sim_dt})")
    sim = SimulationContext(SimulationCfg(dt=float(sim_dt), device=device))
    stage = sim_utils.get_current_stage()

    if add_ground:
        _log("spawning ground plane")
        ground_cfg = sim_utils.GroundPlaneCfg(size=(100.0, 100.0))
        ground_cfg.func("/World/Ground", ground_cfg)

    _log("spawning dome light")
    light_cfg = sim_utils.DomeLightCfg(color=(0.9, 0.9, 0.9), intensity=3000.0)
    light_cfg.func("/World/DomeLight", light_cfg)

    _log(f"referencing SceneSmith USD: {usd_path} -> {prim_path}")
    _spawn_usd_reference(stage, prim_path, usd_path)

    if not keep_usd_physics_scene:
        n = _deactivate_nested_physics_scenes(stage, prim_path)
        if n:
            _log(f"deactivated {n} nested PhysicsScene prim(s); using Isaac Lab's")

    if collision_override != "keep":
        mesh_count = _apply_collision_to_subtree(stage, prim_path, collision_override)
        _log(f"applied {collision_override!r} collision to {mesh_count} mesh prims")
    else:
        _log("using physics baked into the USD export (collision_override='keep')")

    if camera_eye is None or camera_target is None:
        auto_eye, auto_target = _compute_camera_from_bounds(stage, prim_path)
        camera_eye = camera_eye or auto_eye
        camera_target = camera_target or auto_target
        _log(
            "auto camera "
            f"eye={[round(v, 3) for v in camera_eye]} "
            f"target={[round(v, 3) for v in camera_target]}"
        )

    if hasattr(sim, "set_camera_view"):
        sim.set_camera_view(eye=camera_eye, target=camera_target)

    _log("resetting simulation")
    sim.reset()
    _log("playing simulation")
    sim.play()

    settle_steps = max(1, int(round(float(sim_seconds) / float(sim_dt))))
    _log(f"settling simulation for {settle_steps} steps (~{sim_seconds}s)")
    for _ in range(settle_steps):
        sim.step(render=render)

    if interactive:
        if not render:
            raise ValueError("interactive mode requires render=True (a non-headless run)")
        _log(
            "INTERACTIVE: drag dynamic bodies with Shift + Left-click + drag to apply "
            "forces; press Space to pause/resume; close the window to exit."
        )
        # Step indefinitely so the UI thread keeps running and mouse interaction
        # forces are applied. Exit cleanly when the user closes the window.
        while simulation_app is None or simulation_app.is_running():
            sim.step(render=True)

    _log(f"done: scene '{scene_name}' loaded from {usd_path}")


def _sanitize(name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name.strip()).strip("_")
    if not safe:
        safe = "Scene"
    if safe[0].isdigit():
        safe = f"Scene_{safe}"
    return safe
