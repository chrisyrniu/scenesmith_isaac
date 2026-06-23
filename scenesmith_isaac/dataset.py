"""Discovery helpers for SceneSmith scene exports.

A SceneSmith scene directory (e.g. ``dataset/scene_000``) holds the USD export
produced by the SceneSmith MuJoCo/USD exporter at::

    <scene_dir>/mujoco/usd/scene_scene_<name>.usda     # root stage (Z-up, meters)
    <scene_dir>/mujoco/usd/Payload/                    # geometry, materials, physics

The root ``*.usda`` directly under ``mujoco/usd/`` is self-contained: it payloads
``Payload/Contents.usda`` which composes geometry + baked physics (rigid bodies,
colliders, friction materials). That single file is all Isaac needs.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Default location of the SceneSmith dataset relative to this repo:
#   <...>/scenesmith/scenesmith_isaac/scenesmith_isaac/dataset.py
#   parents[2] == <...>/scenesmith
DEFAULT_DATASET_DIR = Path(__file__).resolve().parents[2] / "scenesmith" / "dataset"


@dataclass(frozen=True)
class SceneSmithScene:
    """A discovered SceneSmith scene and its self-contained USD stage."""

    name: str
    scene_dir: Path
    usd_path: Path


def find_scene_usd(scene_dir: str | Path) -> Path:
    """Return the root USD stage for a SceneSmith scene directory.

    Looks for ``<scene_dir>/mujoco/usd/*.usda`` (non-recursive, so ``Payload/``
    sublayers are ignored). Prefers a file named ``scene_*.usda`` when several
    root files are present.
    """
    scene_dir = Path(scene_dir).expanduser().resolve()
    usd_dir = scene_dir / "mujoco" / "usd"
    if not usd_dir.is_dir():
        raise FileNotFoundError(
            f"No USD export found at {usd_dir}. Run the SceneSmith exporter with "
            f"`--usd` first: python scripts/export_scene_to_mujoco.py {scene_dir} "
            f"-o {scene_dir}/mujoco --usd"
        )

    candidates = sorted(p for p in usd_dir.glob("*.usda") if p.is_file())
    if not candidates:
        raise FileNotFoundError(f"No root *.usda stage found in {usd_dir}")

    for candidate in candidates:
        if candidate.name.startswith("scene_"):
            return candidate
    return candidates[0]


def discover_scenes(dataset_dir: str | Path = DEFAULT_DATASET_DIR) -> list[SceneSmithScene]:
    """Discover all SceneSmith scenes with a USD export under ``dataset_dir``."""
    dataset_dir = Path(dataset_dir).expanduser().resolve()
    if not dataset_dir.is_dir():
        raise FileNotFoundError(f"Dataset directory does not exist: {dataset_dir}")

    scenes: list[SceneSmithScene] = []
    for child in sorted(dataset_dir.iterdir()):
        if not child.is_dir():
            continue
        try:
            usd_path = find_scene_usd(child)
        except FileNotFoundError:
            continue
        scenes.append(SceneSmithScene(name=child.name, scene_dir=child, usd_path=usd_path))
    return scenes


def resolve_scene(
    *,
    scene: str | None = None,
    scene_dir: str | Path | None = None,
    usd: str | Path | None = None,
    dataset_dir: str | Path = DEFAULT_DATASET_DIR,
) -> SceneSmithScene:
    """Resolve a single scene from one of three mutually-exclusive selectors.

    Precedence: explicit ``usd`` path > explicit ``scene_dir`` > ``scene`` name
    looked up inside ``dataset_dir``.
    """
    if usd is not None:
        usd_path = Path(usd).expanduser().resolve()
        if not usd_path.is_file():
            raise FileNotFoundError(f"USD file does not exist: {usd_path}")
        # scene_dir is best-effort: <scene>/mujoco/usd/<file>.usda -> <scene>
        scene_root = usd_path.parents[2] if len(usd_path.parents) >= 3 else usd_path.parent
        return SceneSmithScene(name=scene_root.name, scene_dir=scene_root, usd_path=usd_path)

    if scene_dir is not None:
        scene_root = Path(scene_dir).expanduser().resolve()
        return SceneSmithScene(
            name=scene_root.name, scene_dir=scene_root, usd_path=find_scene_usd(scene_root)
        )

    if scene is not None:
        scenes = discover_scenes(dataset_dir)
        by_name = {s.name: s for s in scenes}
        if scene in by_name:
            return by_name[scene]
        available = ", ".join(s.name for s in scenes) or "(none)"
        raise ValueError(
            f"Scene {scene!r} not found in {Path(dataset_dir).expanduser().resolve()}. "
            f"Available: {available}"
        )

    raise ValueError("Specify one of: scene (name), scene_dir, or usd.")
