import json
import math
import struct
from pathlib import Path

import pytest

from facekey.expression_presets import (
    BUILTIN_PRESETS,
    load_custom_presets,
    preset_weights,
    save_custom_presets,
)


def test_intensity_scales_pose_without_changing_definition():
    original = dict(BUILTIN_PRESETS["Happy"])
    half = preset_weights(original, 0.5)
    assert half["mouthSmileLeft"] == pytest.approx(original["mouthSmileLeft"] / 2)
    assert preset_weights(original, 0) == dict.fromkeys(original, 0.0)
    assert preset_weights(original, 1) == original
    assert BUILTIN_PRESETS["Happy"] == original
    assert preset_weights(BUILTIN_PRESETS["Neutral"], 1) == {}


@pytest.mark.parametrize("bad", [-0.01, 1.01, math.nan, math.inf, True, "0.5"])
def test_invalid_intensity_is_rejected(bad):
    with pytest.raises(ValueError):
        preset_weights(BUILTIN_PRESETS["Happy"], bad)


def test_custom_presets_round_trip_and_can_replace_file(tmp_path):
    path = tmp_path / "my poses.json"
    poses = {"Soft smile": {"mouthSmileLeft": 0.27, "mouthSmileRight": 0.31},
             "My blink": {"eyeBlinkLeft": 1}}
    save_custom_presets(path, poses)
    assert load_custom_presets(path) == poses
    save_custom_presets(path, {"Other": {"jawOpen": 0.4}})
    assert load_custom_presets(path) == {"Other": {"jawOpen": 0.4}}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["my poses.json"]


@pytest.mark.parametrize("weight", [math.nan, math.inf, -1, 1.01, True, None])
def test_bad_weight_is_rejected_without_overwriting_existing_file(tmp_path, weight):
    path = tmp_path / "poses.json"
    path.write_text("keep existing", encoding="utf-8")
    with pytest.raises(ValueError):
        save_custom_presets(path, {"bad": {"jawOpen": weight}})
    assert path.read_text(encoding="utf-8") == "keep existing"


def test_rejects_unknown_file_version_and_malformed_shape(tmp_path):
    path = tmp_path / "poses.json"
    for payload in ({"version": 2, "presets": {}},
                    {"version": True, "presets": {}},
                    {"version": 1, "presets": {"bad": {"jawOpen": 2}}},
                    {"version": 1, "presets": {"": {}}}):
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ValueError):
            load_custom_presets(path)


def test_builtins_use_targets_present_in_prepared_avatar():
    path = Path(__file__).resolve().parents[1] / "experiments/avaturn_expression_v2/avaturn_lip_candidate_strict.glb"
    if not path.is_file():
        pytest.skip("Experimental avatar not present")
    data = path.read_bytes()
    json_length = struct.unpack_from("<I", data, 12)[0]
    document = json.loads(data[20:20 + json_length])
    targets = {name for mesh in document.get("meshes", [])
               for name in mesh.get("extras", {}).get("targetNames", [])}
    used = {name for preset in BUILTIN_PRESETS.values() for name in preset}
    assert used <= targets
