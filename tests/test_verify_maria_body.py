"""Verify that preservation checks detect timing and skin-data changes."""
import importlib.util
import struct
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    "verify_maria_body", Path(__file__).parents[1] / "tools" / "verify_maria_body.py"
)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


def animation_fixture():
    # Two times and two translation samples, encoded as float32 glTF data.
    blob = struct.pack("<8f", 0.25, 0.5, 0, 0, 0, 1, 2, 3)
    doc = {
        "nodes": [{"name": "head"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8},
                        {"buffer": 0, "byteOffset": 8, "byteLength": 24}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR"},
                      {"bufferView": 1, "componentType": 5126, "count": 2, "type": "VEC3"}],
        "animations": [{"name": "idle", "samplers": [{"input": 0, "output": 1}],
                        "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}],
    }
    return doc, blob


def test_animation_preservation_detects_changed_timestamp():
    doc, blob = animation_fixture()
    assert verify.compare_animation(doc, [blob], doc, [blob]) == 1
    changed = struct.pack("<f", 0.0) + blob[4:]
    with pytest.raises(AssertionError, match="input samples changed"):
        verify.compare_animation(doc, [blob], doc, [changed])


def test_interleaved_accessor_and_out_of_bounds_rejected():
    doc = {"bufferViews": [{"buffer": 0, "byteOffset": 0, "byteStride": 8}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR"}]}
    blob = struct.pack("<4f", 0.1, 9, 0.2, 9)
    _, packed = verify.accessor(doc, [blob], 0)
    assert packed == struct.pack("<2f", 0.1, 0.2)
    with pytest.raises(ValueError, match="buffer bounds"):
        verify.accessor(doc, [blob[:8]], 0)


def test_morph_layout_rejects_inconsistent_vertex_counts():
    doc = {"accessors": [{"count": 3}, {"count": 3}],
           "meshes": [{"name": "face", "extras": {"targetNames": ["jawOpen"]},
                       "weights": [0.0], "primitives": [
                           {"attributes": {"POSITION": 0}, "targets": [{"POSITION": 1}]}]}]}
    assert verify.check_morph_layout(doc) == 1
    doc["accessors"][1]["count"] = 2
    with pytest.raises(AssertionError, match="wrong vertex count"):
        verify.check_morph_layout(doc)


def test_node_hierarchy_detects_reparenting_and_local_transform_changes():
    source = {"nodes": [{"name": "head", "children": [1]},
                        {"name": "jaw", "translation": [0, 1, 0]}]}
    assert verify.check_node_hierarchy(source, source) == 2
    reparented = {"nodes": [{"name": "head"},
                            {"name": "jaw", "translation": [0, 1, 0]}]}
    with pytest.raises(AssertionError, match="child relationship changed"):
        verify.check_node_hierarchy(source, reparented)
    moved = {"nodes": [{"name": "head", "children": [1]},
                       {"name": "jaw", "translation": [0, 2, 0]}]}
    with pytest.raises(AssertionError, match="local translation changed"):
        verify.check_node_hierarchy(source, moved)
