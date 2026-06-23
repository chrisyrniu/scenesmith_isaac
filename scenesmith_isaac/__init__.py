"""Load SceneSmith scene exports in Isaac Sim / Isaac Lab.

SceneSmith generates simulation-ready indoor scenes whose USD export (produced by
``scripts/export_scene_to_mujoco.py --usd`` in the SceneSmith repo) is a fully
self-contained, physics-baked stage. This package references that USD into an
Isaac Lab stage and steps the simulation.
"""

from __future__ import annotations

from .dataset import (
    DEFAULT_DATASET_DIR,
    SceneSmithScene,
    discover_scenes,
    find_scene_usd,
    resolve_scene,
)

__all__ = [
    "DEFAULT_DATASET_DIR",
    "SceneSmithScene",
    "discover_scenes",
    "find_scene_usd",
    "resolve_scene",
]
