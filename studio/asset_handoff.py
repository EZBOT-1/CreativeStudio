"""Read-only, typed references for handoff between CreativeStudio workspaces."""
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal
import json
import stat

from dashboard_outputs import KINDS, asset_path, output_kind
from generation_records import read as read_recipe

AssetKind = Literal["image", "mesh", "splat", "point-cloud", "video", "audio"]
_KIND = {"Image": "image", "3D model": "mesh", "Gaussian splat": "splat",
         "Video": "video", "Audio": "audio"}
_PRIVATE_FOLDERS = {"inputs", "temp", "references", "cache", "backgrounds", "attachments",
                    "uploads", "secrets"}
_PRIVATE_STEMS = {"source", "input", "mask", "reference", "original", "reference_image",
                  "source_image", "reference_audio", "voice-reference"}
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass(frozen=True)
class Target:
    workspace: str
    action: str
    consumer: str


@dataclass(frozen=True)
class AssetReference:
    schema: int
    asset: str
    name: str
    kind: AssetKind
    format: str
    size_bytes: int
    modified_ns: int
    recipe_available: bool
    parent: str | None
    targets: tuple[Target, ...]

    def record(self):
        result = asdict(self)
        result["targets"] = [asdict(row) for row in self.targets]
        # JavaScript Numbers cannot faithfully carry a filesystem nanosecond timestamp.
        result["modified_ns"] = str(self.modified_ns)
        return result


def _owned_file(root, asset):
    if not isinstance(asset, str) or len(asset) > 1024 or any(
        ord(char) < 32 or char in '\\:%?#' for char in asset
    ):
        raise ValueError("Choose a local generated output.")
    parts = asset.split("/")
    if len(parts) < 2 or parts[0] != "generated" or any(
        part in {"", ".", ".."} or part.rstrip(" .") != part for part in parts
    ):
        raise ValueError("Choose a local generated output.")
    if any(part.casefold() in _PRIVATE_FOLDERS for part in parts[1:-1]):
        raise ValueError("Input, attachment and cache files cannot be handed off.")
    path = root
    try:
        for part in parts:
            path /= part
            props = path.lstat()
            if stat.S_ISLNK(props.st_mode) or getattr(props, "st_file_attributes", 0) & _REPARSE:
                raise ValueError("Linked assets cannot be handed off.")
        if not stat.S_ISREG(props.st_mode) or not props.st_size:
            raise ValueError("Choose a nonempty generated file.")
    except OSError as error:
        raise ValueError("Choose an existing generated output.") from error
    return path


def _asset(root, asset):
    path = _owned_file(root, asset)
    if path.suffix.lower() not in KINDS:
        raise ValueError("This is not a supported generated image, mesh, splat, video or audio file.")
    if path.stem.casefold() in _PRIVATE_STEMS or path.stem.casefold().startswith("voice-reference-"):
        raise ValueError("Source/reference files cannot be handed off.")
    return asset_path(root, asset, None)


def _optional_sidecar(root, path):
    try:
        props = _owned_file(root, path.relative_to(root).as_posix()).stat()
        if props.st_size <= 256_000:
            return path
    except (ValueError, OSError):
        pass
    return None


def _targets(path, kind, size):
    # Format compatibility only; callers also check runtime availability / current job state.
    if kind == "image":
        return ((Target("three", "use-front-reference", "Api.dashboard_send_image"),)
                if size <= 30_000_000 else ())
    if kind == "mesh":
        return (Target("model-edit", "open-editable-model", "Api.model_edit_open"),
                Target("rigging", "prepare-geometry", "Api.dashboard_open_rig"),
                Target("view", "prepare-viewer", "Api.dashboard_open_rig"))
    if kind == "video" and size <= 500_000_000:
        return (Target("editor", "open-single-clip", "video_editor.Editor.choose"),)
    # No explicit path-based audio handoff in the current Media Tools API. A splat
    # needs a separately authorized conversion, not a claim it is a normal mesh.
    return ()


def describe(app, asset: str, *, provenance=True) -> AssetReference:
    root = Path(app).resolve()
    path = _asset(root, asset)
    kind = _KIND[output_kind(path)]
    if kind == "mesh" and path.suffix.lower() == ".ply":
        with path.open("rb") as stream:
            header, marker, _ = stream.read(16384).partition(b"end_header")
        has_faces = bool(marker) and any(
            len(fields) == 3 and fields[:2] == [b"element", b"face"]
            and fields[2].isdigit() and fields[2].lstrip(b"0")
            for fields in map(bytes.split, header.splitlines())
        )
        if not has_faces:
            kind = "point-cloud"
    props = path.stat()
    recipe = _optional_sidecar(root, path.with_suffix(".generation.json")) if provenance else None
    variant = _optional_sidecar(root, path.with_suffix(path.suffix + ".variant.json")) if provenance else None
    parent = None
    if variant is not None:
        try:
            record = json.loads(variant.read_text(encoding="utf-8"))
            if isinstance(record, dict):
                prior = _asset(root, record.get("source"))
                if prior != path and output_kind(prior) == output_kind(path):
                    parent = prior.relative_to(root).as_posix()
        except (OSError, ValueError, RecursionError):
            pass
    try:
        has_recipe = recipe is not None and isinstance(read_recipe(path), dict)
    except (UnicodeError, RecursionError):
        has_recipe = False
    return AssetReference(1, path.relative_to(root).as_posix(), path.name, kind,
                          path.suffix.lower().lstrip("."), props.st_size, props.st_mtime_ns,
                          has_recipe, parent, _targets(path, kind, props.st_size))


def resolve_for_target(app, reference: AssetReference, workspace: str, action: str) -> Path:
    """Recheck the relative address and lightweight version before using a consumer."""
    current = describe(app, reference.asset)
    if (current.size_bytes, current.modified_ns, current.kind) != (
        reference.size_bytes, reference.modified_ns, reference.kind
    ):
        raise ValueError("This asset changed. Choose its current version first.")
    if not any(row.workspace == workspace and row.action == action for row in current.targets):
        raise ValueError("This asset is not compatible with the requested workspace action.")
    return _asset(Path(app).resolve(), current.asset)
