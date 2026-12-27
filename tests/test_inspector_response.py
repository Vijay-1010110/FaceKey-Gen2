"""Response controls and the actual Three.js mixer (via the bundled library)."""
from pathlib import Path
import shutil
import subprocess

import pytest

from facekey.model_viewer.cli import arguments_for, parser
from facekey.model_viewer.response import avatar_response


def test_tuning_keeps_jaw_independent_and_preserves_raw_and_missing():
    raw = {"jawOpen": .4, "lipSeparation": .65, "mouthUpperUpRight": .7,
           "mouthSmileLeft": .3, "eyeBlinkLeft": .7, "eyeLookDownLeft": .8}
    before = raw.copy()
    pose = avatar_response(raw)
    assert raw == before and pose.keys() == raw.keys()
    assert pose["jawOpen"] == .4 and pose["mouthSmileLeft"] == .3
    assert 0 < pose["lipSeparation"] < .65
    assert pose["eyeBlinkLeft"] == 1 and pose["eyeLookDownLeft"] == 0
    assert avatar_response({"lipSeparation": .8}) == {"lipSeparation": .8}
    assert avatar_response({"jawOpen": .9}) == {"jawOpen": .9}
    assert avatar_response({"jawOpen": 1, "lipSeparation": .05})["lipSeparation"] == 0
    assert avatar_response({}) == {}


def test_cli_response_matches_mcp():
    args = parser().parse_args(["set-response", "direct"])
    assert arguments_for(args) == ("set_response", {"response": "direct"})


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js renderer test")
def test_renderer_uses_all_morphs_before_skinning():
    web = Path(__file__).resolve().parents[1] / "src/facekey/model_viewer/web"
    subprocess.run(["node", "-e", """
        const assert = require('node:assert/strict');
        const THREE = require('./vendor/three.min.js');
        const code = require('node:fs').readFileSync('morphs.js', 'utf8');
        const mixer = new Function('THREE', code + '\\nreturn facekeyMixer;')(THREE);
        const geom = new THREE.BufferGeometry();
        const vector = (x,y,z) => new THREE.Float32BufferAttribute([x,y,z], 3);
        geom.setAttribute('position', vector(1,2,3));
        geom.setAttribute('normal', vector(0,0,1));
        geom.morphTargetsRelative = true;
        geom.morphAttributes.position = Array.from({length:12}, (_,i) => vector(i+1,0,0));
        geom.morphAttributes.normal = Array.from({length:12}, () => vector(0,1,0));
        const mesh = new THREE.Mesh(geom, new THREE.MeshStandardMaterial());
        const weights = mesh.morphTargetInfluences;
        const blend = mixer(mesh);
        weights.fill(.5);
        blend();
        const attrs = mesh.geometry.attributes;
        assert.deepEqual([...attrs.position.array], [40,2,3]);
        assert.deepEqual([...attrs.normal.array], [0,6,1]);
        assert.equal(mesh.morphTargetInfluences, undefined);
        weights.fill(0);
        weights[11] = 1;
        blend();
        blend();
        assert.deepEqual([...attrs.position.array], [13,2,3]);
        assert.deepEqual([...geom.attributes.position.array], [1,2,3]);
        weights.fill(0);
        blend();
        assert.deepEqual([...attrs.position.array], [1,2,3]);
    """], cwd=web, check=True, timeout=20)
