"""Compare a source glTF's body animation, skin and textures with a GLB.

The facial mesh may have deliberate topology changes; they are reported rather
than assumed identical. This is an interchange check, not a visual or
anatomical validation. Run without Blender or webcam access::

    python tools/verify_maria_body.py --source SOURCE.gltf --rig RIG.glb
"""
from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path
from urllib.parse import unquote


def read_source(path: Path) -> tuple[dict, list[bytes]]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    blobs = []
    for entry in doc.get("buffers", []):
        uri = entry.get("uri")
        if not uri or uri.startswith("data:"):
            raise ValueError("Source must use explicit external local buffers")
        blobs.append((path.parent / unquote(uri)).read_bytes())
    return doc, blobs


def read_glb(path: Path) -> tuple[dict, list[bytes]]:
    raw = path.read_bytes()
    magic, version, length = struct.unpack_from("<4sII", raw)
    if magic != b"glTF" or version != 2 or length != len(raw):
        raise ValueError("Invalid glTF 2.0 GLB header")
    pos, document, binary = 12, None, None
    while pos < len(raw):
        size, kind = struct.unpack_from("<I4s", raw, pos)
        pos += 8
        if pos + size > len(raw):
            raise ValueError("Truncated GLB chunk")
        payload = raw[pos:pos + size]
        pos += size
        if kind == b"JSON":
            document = json.loads(payload)
        elif kind == b"BIN\0":
            binary = payload
    if document is None or binary is None:
        raise ValueError("GLB needs JSON and binary chunks")
    return document, [binary]


def accessor(doc: dict, blobs: list[bytes], index: int) -> tuple[tuple, bytes]:
    """Return structural metadata and packed element bytes, removing stride."""
    a = doc["accessors"][index]
    if "sparse" in a or "bufferView" not in a:
        raise ValueError("Sparse or bufferless animation/skin accessor not supported")
    view = doc["bufferViews"][a["bufferView"]]
    widths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
    sizes = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
    element_size = widths[a["type"]] * sizes[a["componentType"]]
    stride = view.get("byteStride", element_size)
    start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
    blob = blobs[view.get("buffer", 0)]
    if stride < element_size or start < 0 or (a["count"] and start + (a["count"] - 1) * stride + element_size > len(blob)):
        raise ValueError("Accessor exceeds buffer bounds or has invalid stride")
    data = b"".join(blob[start + i * stride:start + i * stride + element_size]
                    for i in range(a["count"]))
    return ((a["type"], a["componentType"], a["count"], bool(a.get("normalized", False))), data)


def named_channels(doc: dict, clip: dict) -> dict[tuple[str, str], tuple[dict, dict]]:
    result = {}
    for channel in clip.get("channels", []):
        target = channel["target"]
        node_name = doc["nodes"][target["node"]].get("name")
        key = (node_name, target["path"])
        if not node_name or key in result:
            raise ValueError(f"Unnamed or duplicate animation channel {key}")
        result[key] = (channel, clip["samplers"][channel["sampler"]])
    return result


def compare_animation(source: dict, source_blobs: list[bytes], rig: dict, rig_blobs: list[bytes]) -> int:
    rig_clips = {clip.get("name"): clip for clip in rig.get("animations", [])}
    if len(rig_clips) != len(rig.get("animations", [])):
        raise ValueError("Duplicate rig animation names")
    checked = 0
    for original in source.get("animations", []):
        name = original.get("name")
        if name not in rig_clips:
            raise AssertionError(f"Body clip missing: {name}")
        old = named_channels(source, original)
        new = named_channels(rig, rig_clips[name])
        for target, (_, a) in old.items():
            if target not in new:
                raise AssertionError(f"Clip {name}: missing channel {target}")
            b = new[target][1]
            if a.get("interpolation", "LINEAR") != b.get("interpolation", "LINEAR"):
                raise AssertionError(f"Clip {name}: interpolation changed for {target}")
            for field in ("input", "output"):
                if accessor(source, source_blobs, a[field]) != accessor(rig, rig_blobs, b[field]):
                    raise AssertionError(f"Clip {name}: {field} samples changed for {target}")
            checked += 1
    return checked


def bind_data(doc: dict, blobs: list[bytes], skin: dict) -> dict[str, bytes]:
    names = [doc["nodes"][index].get("name") for index in skin["joints"]]
    if not all(names) or len(set(names)) != len(names):
        raise ValueError("Skin contains duplicate or unnamed joints")
    metadata, matrices = accessor(doc, blobs, skin["inverseBindMatrices"])
    if metadata[:3] != ("MAT4", 5126, len(names)):
        raise ValueError("Expected one float MAT4 inverse bind matrix per joint")
    return {name: matrices[i * 64:(i + 1) * 64] for i, name in enumerate(names)}


def check_skin(source: dict, source_blobs: list[bytes], rig: dict, rig_blobs: list[bytes]) -> int:
    original = bind_data(source, source_blobs, source["skins"][0])
    for skin in rig.get("skins", []):
        candidate = bind_data(rig, rig_blobs, skin)
        if all(candidate.get(name) == value for name, value in original.items()):
            return len(original)
    raise AssertionError("No rig skin preserves every original joint and inverse bind matrix")


def check_node_hierarchy(source: dict, rig: dict) -> int:
    """Check the source's named nodes, local transforms and child relationships."""
    def by_name(doc: dict) -> dict[str, dict]:
        result = {}
        for node in doc.get("nodes", []):
            name = node.get("name")
            if not name or name in result:
                raise ValueError("Nodes must have unique names for hierarchy comparison")
            result[name] = node
        return result

    old_nodes, new_nodes = by_name(source), by_name(rig)
    for name, node in old_nodes.items():
        candidate = new_nodes.get(name)
        if candidate is None:
            raise AssertionError(f"Original node missing: {name}")
        for field in ("matrix", "translation", "rotation", "scale"):
            if node.get(field) != candidate.get(field):
                raise AssertionError(f"Node {name}: local {field} changed")
        old_children = {source["nodes"][i].get("name") for i in node.get("children", [])}
        new_children = {rig["nodes"][i].get("name") for i in candidate.get("children", [])}
        if not old_children <= new_children:
            raise AssertionError(f"Node {name}: original child relationship changed")
    return len(old_nodes)


def check_images(source: dict, source_path: Path, rig: dict, rig_blobs: list[bytes]) -> int:
    by_name = {image.get("name"): image for image in rig.get("images", [])}
    for image in source.get("images", []):
        name, uri = image.get("name"), image.get("uri")
        candidate = by_name.get(name)
        if not candidate or "bufferView" not in candidate or not uri:
            raise AssertionError(f"Original texture missing or not embedded: {name}")
        original = (source_path.parent / unquote(uri)).read_bytes()
        view = rig["bufferViews"][candidate["bufferView"]]
        start, length = view.get("byteOffset", 0), view["byteLength"]
        payload = rig_blobs[view.get("buffer", 0)][start:start + length]
        if original != payload:
            raise AssertionError(f"Original texture bytes changed: {name}")
    return len(source.get("images", []))


def describe_mesh(source: dict, source_blobs: list[bytes], rig: dict, rig_blobs: list[bytes]) -> None:
    original = source["meshes"][0]["primitives"][0]
    target = next((mesh for mesh in rig["meshes"] if mesh.get("name") == source["meshes"][0].get("name")), None)
    if target is None:
        print("Original mesh name changed; facial topology requires manual review.")
        return
    prim = target["primitives"][0]
    print("Original / rig primitive count:", len(source["meshes"][0]["primitives"]), len(target["primitives"]))
    for label, a, b in (("POSITION", original["attributes"].get("POSITION"), prim["attributes"].get("POSITION")),
                        ("indices", original.get("indices"), prim.get("indices")),
                        ("JOINTS_0", original["attributes"].get("JOINTS_0"), prim["attributes"].get("JOINTS_0")),
                        ("WEIGHTS_0", original["attributes"].get("WEIGHTS_0"), prim["attributes"].get("WEIGHTS_0"))):
        if a is not None and b is not None:
            old, new = accessor(source, source_blobs, a), accessor(rig, rig_blobs, b)
            print(f"{label}: source count {old[0][2]}, rig count {new[0][2]}, bytes identical: {old == new}")
    names = target.get("extras", {}).get("targetNames", [])
    if names:
        for primitive in target["primitives"]:
            if len(primitive.get("targets", [])) != len(names):
                raise AssertionError("Mesh primitives have inconsistent morph-target counts")
        print("Mesh primitives share", len(names), "named morph targets")


def check_morph_layout(doc: dict) -> int:
    """Validate per-mesh target names, counts and vertex-count references."""
    checked = 0
    for mesh in doc.get("meshes", []):
        primitives = mesh.get("primitives", [])
        if not any(primitive.get("targets") for primitive in primitives):
            continue
        names = mesh.get("extras", {}).get("targetNames", [])
        if not names or len(set(names)) != len(names):
            raise AssertionError(f"Mesh {mesh.get('name')} has absent or duplicate target names")
        if "weights" in mesh and len(mesh["weights"]) != len(names):
            raise AssertionError(f"Mesh {mesh.get('name')} has the wrong number of default weights")
        for primitive in primitives:
            targets = primitive.get("targets", [])
            if len(targets) != len(names):
                raise AssertionError(f"Mesh {mesh.get('name')} has inconsistent primitive target counts")
            base_count = doc["accessors"][primitive["attributes"]["POSITION"]]["count"]
            for target in targets:
                for accessor_id in target.values():
                    if doc["accessors"][accessor_id]["count"] != base_count:
                        raise AssertionError(f"Mesh {mesh.get('name')} has a morph accessor with the wrong vertex count")
            checked += 1
    return checked


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--rig", type=Path, required=True)
    args = parser.parse_args()
    source, source_blobs = read_source(args.source)
    rig, rig_blobs = read_glb(args.rig)
    channels = compare_animation(source, source_blobs, rig, rig_blobs)
    joints = check_skin(source, source_blobs, rig, rig_blobs)
    nodes = check_node_hierarchy(source, rig)
    images = check_images(source, args.source, rig, rig_blobs)
    print(f"Verified {len(source.get('animations', []))} body clips / {channels} channels, {joints} joint bind matrices, {nodes} original nodes, and {images} embedded textures.")
    print("Checked named morph layout on", check_morph_layout(rig), "primitives.")
    describe_mesh(source, source_blobs, rig, rig_blobs)
    print("Visual behavior, altered mouth topology and cross-application compatibility still require inspection.")


if __name__ == "__main__":
    main()
