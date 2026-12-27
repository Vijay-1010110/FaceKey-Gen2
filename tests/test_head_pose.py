"""Head pose basis, time-aware smoothing, and world-to-bone conversion."""
import math
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest

from facekey.geometry.head_pose import head_angles, display_rotations
from facekey.model_viewer.cli import parser, arguments_for


def test_rotation_order_and_units():
    p, y, r = map(math.radians, [17, -21, 9])
    c, s = math.cos, math.sin
    rx = np.array([[1,0,0],[0,c(p),-s(p)],[0,s(p),c(p)]])
    ry = np.array([[c(y),0,s(y)],[0,1,0],[-s(y),0,c(y)]])
    rz = np.array([[c(r),-s(r),0],[s(r),c(r),0],[0,0,1]])
    m = np.eye(4)
    m[:3, :3] = 1.005 * (rz @ ry @ rx)
    m[:3, 3] = [1, 4, -50]
    assert head_angles(m.tolist()) == pytest.approx((17, -21, 9))


@pytest.mark.parametrize("m", [None, [], "bad", np.zeros((4,4)), np.eye(3),
                                np.diag([-1,1,1,1]), np.diag([np.nan,1,1,1])])
def test_missing_and_unreliable(m):
    assert head_angles(m) is None


def test_vfr_and_missing():
    samples = [(5,0,0), (7,4,0), (7,0,0), None, (1,1,1), (3,3,3)]
    out = display_rotations([0,.02,.08,.09,.12,.28], samples)
    assert out[0][1] > out[2][1] > 0
    assert out[3:] == samples[3:]
    assert display_rotations([i*.04 for i in range(15)], [(8,2,4)] * 15)[7] == pytest.approx((0,2,4))


def test_head_cli():
    assert arguments_for(parser().parse_args(["follow-video"])) == ("follow_video", {})
    assert arguments_for(parser().parse_args(["set-head-gain", "1.5"])) == ("set_head_gain", {"gain":1.5})
    with pytest.raises(ValueError):
        arguments_for(parser().parse_args(["set-head-gain", "2.1"]))


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js renderer test")
def test_bones_move_relative_to_rest_and_do_not_drift():
    web = Path(__file__).resolve().parents[1] / "src/facekey/model_viewer/web"
    subprocess.run(["node", "-e", """
        const assert = require('node:assert/strict');
        const T = require('./vendor/three.min.js');
        const code = require('node:fs').readFileSync('head.js', 'utf8');
        const rig = new Function('THREE', code + '\\nreturn facekeyHeadRig;')(T);
        const root = new T.Group(), neck = new T.Bone(), head = new T.Bone();
        neck.name = 'Neck'; head.name = 'Head';
        root.rotation.y = .21;
        neck.rotation.x = .4; head.rotation.x = -.16;
        root.add(neck); neck.add(head);
        const world = o => o.getWorldQuaternion(new T.Quaternion());
        const rest = world(head), neckRest = world(neck), parent = world(root);
        const apply = rig(root);
        const rotation = new T.Quaternion().setFromEuler(new T.Euler(.1,.2,-.3,'ZYX'));
        for(let i=0;i<100;i++) apply([.1,.2,-.3].map(T.MathUtils.radToDeg));
        assert(world(head).angleTo(rotation.clone().multiply(rest)) < 1e-6);
        assert(world(neck).angleTo(neckRest) > .01);
        assert(world(root).angleTo(parent) < 1e-6);
        apply([0,0,0]);
        assert(world(neck).angleTo(neckRest) < 1e-6);
        assert(world(head).angleTo(rest) < 1e-6);
    """], cwd=web, check=True, timeout=30)
