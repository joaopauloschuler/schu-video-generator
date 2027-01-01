"""The files a ``web`` scene's page loaded, as recorded beside its clip.

``WebPage`` notes every file it serves (a project file, or one of vidgen's under ``__vidgen__/``)
with its SHA-256, and a project file that was asked for but missing as ``None``. The clip's
record keeps that map; the clip is drawn again and the render fingerprint changes when any of
those files now differs. No browser here: the fingerprint uses this module.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from vidgen.web.entry import inside
from vidgen.web.libs import LIB_FOLDER, NOT_SHIPPED, lib_file

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
#: The URL path prefix of vidgen's own files (not project paths).
VIDGEN_PREFIX = "__vidgen__/"
#: vidgen's files a page may load, by their path after :data:`VIDGEN_PREFIX`: the bundled
#: three.js (``three/``), its shipped add-ons (``three/addons/``), the shipped libraries
#: (``libs/<package>/<file>``, :mod:`vidgen.web.libs`) and the bundled fonts (``fonts/<family folder>/<file>``).
THREE_FILES: tuple[str, ...] = ("three.module.js", "three.core.js")
#: The folder of the shipped three.js add-ons after ``three/`` (``examples/jsm/`` of the npm
#: package ``three`` of :data:`THREE_VERSION`, copied unmodified).
ADDONS_FOLDER = "addons"
THREE_VERSION = "0.186.1"
#: Every shipped add-on file, by its path under :data:`ADDONS_FOLDER`: the chosen ones and the
#: files they import (``Pass``, ``MaskPass``, the three shaders, ``SkeletonUtils``).
THREE_ADDONS: tuple[str, ...] = (
    "controls/OrbitControls.js",
    "environments/RoomEnvironment.js",
    "geometries/RoundedBoxGeometry.js",
    "lines/Line2.js", "lines/LineGeometry.js", "lines/LineMaterial.js", "lines/LineSegments2.js",
    "lines/LineSegmentsGeometry.js",
    "loaders/GLTFLoader.js", "loaders/SVGLoader.js",
    "postprocessing/EffectComposer.js", "postprocessing/MaskPass.js", "postprocessing/OutputPass.js",
    "postprocessing/Pass.js", "postprocessing/RenderPass.js", "postprocessing/ShaderPass.js",
    "postprocessing/UnrealBloomPass.js",
    "renderers/CSS2DRenderer.js",
    "shaders/CopyShader.js", "shaders/LuminosityHighPassShader.js", "shaders/OutputShader.js",
    "utils/BufferGeometryUtils.js", "utils/SkeletonUtils.js",
)
FONT_SUFFIXES: tuple[str, ...] = (".ttf", ".otf")
#: The folder of vidgen's own ES modules for pages after ``__vidgen__/`` (``data/web/modules/``).
MODULES_FOLDER = "modules"
#: vidgen's own modules a page may import, by import name -> file in :data:`MODULES_FOLDER`
#: (``vidgen/motion``: easing and other small functions pages move things with;
#: ``vidgen/journey``: record and sample trips in simulation seconds;
#: ``vidgen/planet-surface``: spherical coordinates and radial terrain;
#: ``vidgen/planet-exoplanets``: seeded planetary systems, with rings and binary stars in ``vidgen/planet-rings``;
#: ``vidgen/planet-worlds``: the catalogue, including the Moon and Mercury in
#: ``vidgen/planet-airless``, Venus and Io in ``vidgen/planet-volcanic`` and noise in ``vidgen/planet-noise``;
#: ``vidgen/planet-ice``: the icy moons and Pluto;
#: ``vidgen/planet-giants``, ``vidgen/planet-storms`` and ``vidgen/planet-aerostat``: gas and ice giant flight;
#: ``vidgen/planet-earth``: terrain from ``vidgen/planet-earth-data`` and ``vidgen/planet-earth-map``;
#: ``vidgen/planet-motion``: motion blur in live driving and low flight;
#: ``vidgen/planet-water``, ``vidgen/planet-clouds``, ``vidgen/planet-vegetation`` and ``vidgen/planet-scatter``: scenery;
#: ``vidgen/planet-environment``: solar time and weather, with dust and plumes in ``vidgen/planet-particles``;
#: ``vidgen/planet-rover`` and ``vidgen/planet-amphibious``: six-wheel rover, pontoons and ice drill;
#: ``vidgen/planet-ocean`` and ``vidgen/planet-seabed``: survey ROV and submarine terrain;
#: ``vidgen/planet-flight`` and ``vidgen/planet-aircraft``: guided lander and atmospheric plane;
#: ``vidgen/planet-settlements`` and ``vidgen/planet-city``: graded streets, towns and transport hubs;
#: ``vidgen/planet-civilization``, ``vidgen/planet-civilization-data``, ``vidgen/planet-colonies``: cities and world motorways;
#: ``vidgen/planet-shipyard`` and ``vidgen/planet-airfield``: London’s launch stand and Runway 36;
#: ``vidgen/planet-network-world`` and ``vidgen/planet-network-view``: terrain, cities and roads on solid worlds;
#: ``vidgen/planet-network`` and ``vidgen/planet-network-road``: motorway surveys and spatial queries;
#: ``vidgen/planet-network-hub`` and ``vidgen/planet-network-hub-mesh``: interchanges and city access;
#: ``vidgen/planet-motorway`` and ``vidgen/planet-motorway-path``: long-distance routes on a sphere;
#: ``vidgen/planet-motorway-junctions`` and ``vidgen/planet-motorway-access``: ramps and city connections;
#: ``vidgen/planet-motorway-view``, ``vidgen/planet-motorway-mesh`` and ``vidgen/planet-motorway-material``: roads and crossings;
#: ``vidgen/planet-motorway-traffic`` and ``vidgen/planet-motorway-fleet``: two-way traffic and vehicles;
#: ``vidgen/planet-motorway-signs``: direction boards, landmarks and speed limits;
#: ``vidgen/surface-maps``: tiling grain and roughness for terrain, paving and vehicles;
#: ``vidgen/planet-engine`` and ``vidgen/planet-tiles``: adaptive cube-sphere meshes, lighting and sky;
#: ``vidgen/three-finish``: finishing for three.js scenes; ``vidgen/music-time``
#: and ``vidgen/three-kit``: building blocks for music videos; ``vidgen/title-cards``:
#: an opening title and an end card for films; ``vidgen/space-scale``: astronomical
#: scales in three.js, floating origin and depth slices; ``vidgen/parts``: the registry
#: of ready-made parts; ``vidgen/space-sky``: the sky of a space scene, and
#: ``vidgen/space-sky-stars``, the star file its real sky reads; ``vidgen/space-bodies``:
#: planets, moons and rings from a seed; ``vidgen/space-craft``: the spacecraft kit;
#: ``vidgen/space-rover`` and ``vidgen/space-rov``: the rover and survey submersible, with
#: the lake terrain, underwater lights and buildings in ``vidgen/space-lake``, ``vidgen/space-water``
#: and ``vidgen/space-sea-city``; shared parts in ``vidgen/space-cabin`` and ``vidgen/space-fittings``;
#: ``vidgen/space-camera``: camera moves for space scenes; ``vidgen/space-scene``: what the page of a
#: declarative ``space`` scene needs besides the parts; ``vidgen/baked``: pictures baked once and kept
#: between pages in vidgen's cache; ``vidgen/space-air``: the sky seen from inside an
#: atmosphere and aerial perspective; ``vidgen/space-sea``: water to the horizon under that
#: sky; ``vidgen/space-clouds``: cloud decks, towers, lightning and a giant's decks under that sky,
#: ``vidgen/space-land``: ground with relief under that sky, the same world's as
#: ``vidgen/space-bodies`` paints from orbit; ``vidgen/space-plane``: parametrized space
#: plane parts and ready-made planes built on ``vidgen/space-craft``; ``vidgen/space-effects``:
#: re-entry glow, vapour trails, exhaust in air and condensation round a craft;
#: ``vidgen/space-hull``: hulls of giant ships built on ``vidgen/space-craft``;
#: ``vidgen/space-hull-detail``: their fine detail, windows, bays and lights;
#: ``vidgen/space-camera-air``: camera moves in the air and beside giant ships, on ``vidgen/space-camera``'s rig,
#: ``vidgen/space-descent``: one world from orbit to the ground (globe, air, sea, ground and
#: decks joined); ``vidgen/space-scene-air``: the helpers of a declarative space scene in the air
#: or beside a giant ship; ``vidgen/camera-looks``: camera looks, matched sets of the finish's and
#: the camera operator's options; ``vidgen/sculpt``: soft shapes joined into one three.js mesh, a roll bent in every frame;
#: ``vidgen/checks``: the option checks and messages the other modules share).
VIDGEN_MODULES: dict[str, str] = {"vidgen/motion": "motion.js",
                                  "vidgen/journey": "journey.js",
                                  "vidgen/planet-surface": "planet-surface.js",
                                  "vidgen/planet-worlds": "planet-worlds.js",
                                  "vidgen/planet-exoplanets": "planet-exoplanets.js",
                                  "vidgen/planet-rings": "planet-rings.js",
                                  "vidgen/planet-giant-sites": "planet-giant-sites.js",
                                  "vidgen/planet-giants": "planet-giants.js",
                                  "vidgen/planet-storms": "planet-storms.js",
                                  "vidgen/planet-aerostat": "planet-aerostat.js",
                                  "vidgen/planet-airless": "planet-airless.js",
                                  "vidgen/planet-volcanic": "planet-volcanic.js",
                                  "vidgen/planet-ice": "planet-ice.js",
                                  "vidgen/planet-earth": "planet-earth.js",
                                  "vidgen/planet-earth-data": "planet-earth-data.js",
                                  "vidgen/planet-earth-map": "planet-earth-map.js",
                                  "vidgen/planet-water": "planet-water.js",
                                  "vidgen/planet-motion": "planet-motion.js",
                                  "vidgen/planet-clouds": "planet-clouds.js",
                                  "vidgen/planet-lamps": "planet-lamps.js",
                                  "vidgen/planet-scatter": "planet-scatter.js",
                                  "vidgen/planet-vegetation": "planet-vegetation.js",
                                  "vidgen/planet-environment": "planet-environment.js",
                                  "vidgen/planet-particles": "planet-particles.js",
                                  "vidgen/planet-noise": "planet-noise.js",
                                  "vidgen/planet-flight": "planet-flight.js",
                                  "vidgen/planet-aircraft": "planet-aircraft.js",
                                  "vidgen/planet-settlements": "planet-settlements.js",
                                  "vidgen/planet-civilization": "planet-civilization.js",
                                  "vidgen/planet-civilization-data": "planet-civilization-data.js",
                                  "vidgen/planet-colonies": "planet-colonies.js",
                                  "vidgen/planet-network": "planet-network.js",
                                  "vidgen/planet-network-world": "planet-network-world.js",
                                  "vidgen/planet-network-view": "planet-network-view.js",
                                  "vidgen/planet-network-road": "planet-network-road.js",
                                  "vidgen/planet-network-hub": "planet-network-hub.js",
                                  "vidgen/planet-network-hub-mesh": "planet-network-hub-mesh.js",
                                  "vidgen/planet-motorway": "planet-motorway.js",
                                  "vidgen/planet-motorway-path": "planet-motorway-path.js",
                                  "vidgen/planet-motorway-junctions": "planet-motorway-junctions.js",
                                  "vidgen/planet-motorway-access": "planet-motorway-access.js",
                                  "vidgen/planet-motorway-view": "planet-motorway-view.js",
                                  "vidgen/planet-motorway-mesh": "planet-motorway-mesh.js",
                                  "vidgen/planet-motorway-material": "planet-motorway-material.js",
                                  "vidgen/planet-motorway-traffic": "planet-motorway-traffic.js",
                                  "vidgen/planet-motorway-fleet": "planet-motorway-fleet.js",
                                  "vidgen/planet-motorway-signs": "planet-motorway-signs.js",
                                  "vidgen/planet-shipyard": "planet-shipyard.js",
                                  "vidgen/planet-airfield": "planet-airfield.js",
                                  "vidgen/planet-city": "planet-city.js",
                                  "vidgen/planet-districts": "planet-districts.js",
                                  "vidgen/planet-skyline": "planet-skyline.js",
                                  "vidgen/planet-amphibious": "planet-amphibious.js",
                                  "vidgen/planet-seabed": "planet-seabed.js",
                                  "vidgen/planet-ocean": "planet-ocean.js",
                                  "vidgen/planet-rover": "planet-rover.js",
                                  "vidgen/surface-maps": "surface-maps.js",
                                  "vidgen/planet-engine": "planet-engine.js",
                                  "vidgen/planet-tiles": "planet-tiles.js",
                                  "vidgen/three-finish": "three-finish.js", "vidgen/music-time": "music-time.js", "vidgen/three-kit": "three-kit.js",
                                  "vidgen/title-cards": "title-cards.js", "vidgen/space-scale": "space-scale.js", "vidgen/parts": "parts.js",
                                  "vidgen/space-sky": "space-sky.js", "vidgen/space-sky-stars": "space-sky-stars.js",
                                  "vidgen/space-bodies": "space-bodies.js", "vidgen/space-light": "space-light.js",
                                  "vidgen/space-phenomena": "space-phenomena.js", "vidgen/space-craft": "space-craft.js",
                                  "vidgen/space-cabin": "space-cabin.js", "vidgen/space-fittings": "space-fittings.js",
                                  "vidgen/space-rover": "space-rover.js", "vidgen/space-rov": "space-rov.js",
                                  "vidgen/space-lake": "space-lake.js", "vidgen/space-water": "space-water.js",
                                  "vidgen/space-sea-city": "space-sea-city.js",
                                  "vidgen/space-camera": "space-camera.js",
                                  "vidgen/space-scene": "space-scene.js", "vidgen/baked": "baked.js",
                                  "vidgen/space-air": "space-air.js", "vidgen/space-sea": "space-sea.js",
                                  "vidgen/space-clouds": "space-clouds.js", "vidgen/space-land": "space-land.js",
                                  "vidgen/space-plane": "space-plane.js", "vidgen/space-effects": "space-effects.js",
                                  "vidgen/space-hull": "space-hull.js",
                                  "vidgen/space-hull-detail": "space-hull-detail.js",
                                  "vidgen/space-camera-air": "space-camera-air.js",
                                  "vidgen/space-descent": "space-descent.js",
                                  "vidgen/space-scene-air": "space-scene-air.js", "vidgen/camera-looks": "camera-looks.js",
                                  "vidgen/sculpt": "sculpt.js", "vidgen/checks": "checks.js"}
#: The folder of the parts files after ``__vidgen__/`` (``data/web/parts/<module>.js``: each module's
#: ready-made parts for the registry ``vidgen/parts``; imported as ``vidgen/parts/<module>.js``).
PARTS_FOLDER = "parts"


def vidgen_file(rel: str) -> Path | None:
    """The file of vidgen's that ``__vidgen__/<rel>`` names, or ``None``."""
    folder, _, name = rel.partition("/")
    if folder == "three" and name in THREE_FILES:
        return _DATA_DIR / "three" / name
    addon_folder, _, addon = name.partition("/")
    if folder == "three" and addon_folder == ADDONS_FOLDER and addon in THREE_ADDONS:
        return _DATA_DIR / "three" / ADDONS_FOLDER / addon
    if folder == LIB_FOLDER:
        return lib_file(name)
    if folder == MODULES_FOLDER and name in VIDGEN_MODULES.values():
        return _DATA_DIR / "web" / MODULES_FOLDER / name
    if folder == PARTS_FOLDER and "/" not in name and name.endswith(".js"):
        path = inside(_DATA_DIR / "web" / PARTS_FOLDER, name)
        return path if path is not None and path.is_file() else None
    if folder == "fonts" and Path(name).suffix.lower() in FONT_SUFFIXES:
        path = inside(_DATA_DIR / "fonts", name)
        return path if path is not None and path.is_file() else None
    return None


def unshipped_addon(rel: str) -> str | None:
    """The add-on a request for ``rel`` asks for (``loaders/DRACOLoader.js``) when it is under
    ``__vidgen__/three/addons/`` and not one vidgen ships; ``None`` otherwise."""
    prefix = f"{VIDGEN_PREFIX}three/{ADDONS_FOLDER}/"
    if not rel.startswith(prefix):
        return None
    name = rel.removeprefix(prefix)
    return None if name in THREE_ADDONS else name


def unshipped_lib(rel: str) -> str | None:
    """The package a request for ``rel`` asks for when it is under ``__vidgen__/libs/`` and one of
    :data:`vidgen.web.libs.NOT_SHIPPED` (``gsap``); ``None`` otherwise."""
    prefix = f"{VIDGEN_PREFIX}{LIB_FOLDER}/"
    package = rel.removeprefix(prefix).partition("/")[0]
    return package if rel.startswith(prefix) and package in NOT_SHIPPED else None


def served_file(root: Path, rel: str) -> Path | None:
    """The file a request for ``rel`` is answered from: vidgen's (``__vidgen__/...``) or the
    project folder's; ``None`` when there is none (outside the folder, or not vidgen's)."""
    if rel.startswith(VIDGEN_PREFIX):
        return vidgen_file(rel.removeprefix(VIDGEN_PREFIX))
    return inside(root, rel)


def file_sha(path: Path | None) -> str | None:
    """The SHA-256 of the file at ``path``, or ``None`` when it is not a readable file."""
    if path is None:
        return None
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def current_loaded(root: Path, paths: Iterable[str]) -> dict[str, str | None]:
    """Each served path -> the SHA-256 of its file now (``None``: missing)."""
    return {rel: file_sha(served_file(root, rel)) for rel in sorted(set(paths))}


def record_path(folder: Path, scene_id: str) -> Path:
    """The record of a scene's clip in ``folder`` (``<render_dir>/web``): ``<scene_id>.json``."""
    return folder / f"{scene_id}.json"


def read_record(path: Path) -> dict[str, Any] | None:
    """A clip's record (``{key, inputs, loaded}``), or ``None`` when missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def recorded_loaded(path: Path) -> dict[str, str | None]:
    """The ``loaded`` map of the record at ``path`` (empty without one)."""
    record = read_record(path)
    loaded = record.get("loaded") if record is not None else None
    return {str(k): v for k, v in loaded.items()} if isinstance(loaded, dict) else {}


__all__ = ["ADDONS_FOLDER", "FONT_SUFFIXES", "MODULES_FOLDER", "PARTS_FOLDER", "VIDGEN_MODULES", "THREE_ADDONS", "THREE_FILES", "THREE_VERSION", "VIDGEN_PREFIX", "current_loaded",
           "file_sha", "read_record", "record_path", "recorded_loaded", "served_file", "unshipped_addon", "unshipped_lib", "vidgen_file"]
