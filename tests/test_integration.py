"""通过真实 CLI 验证计算、追溯、STEP 与 DXF 的连接。"""

import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import ezdxf
from build123d import import_step
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_reducer_chain():
    # 显式放在仓库内，不依赖系统 /tmp；退出上下文后清理所有产物。
    with tempfile.TemporaryDirectory(prefix=".integration-tmp-", dir=ROOT) as directory:
        out = Path(directory)
        env = dict(os.environ, PYTHON=sys.executable, TMPDIR=directory,
                   PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run(
            ["bash", "examples/端到端_减速器高速轴/run.sh", str(out.relative_to(ROOT))],
            cwd=ROOT, env=env, capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert (out / "kinematics.md").is_file()
        assert json.loads((out / "kinematics.json").read_text(encoding="utf-8"))["results"]
        skeleton = json.loads((out / "calc_skeleton.json").read_text(encoding="utf-8"))
        assert skeleton["checks"] and skeleton["待填写"]
        assert skeleton["checks"][0]["inputs"]["tau_allow"]["value"] is None
        raw = (out / "calc_results.json").read_bytes()
        calc = json.loads(raw)
        assert calc["results"] and all(r["status"] == "PASS" for r in calc["results"])
        assert "PASS" in (out / "calc_report.md").read_text(encoding="utf-8")
        trace = json.loads((out / "reducer_input_shaft.trace.json").read_text(encoding="utf-8"))
        assert trace["calc_results_sha256"] == hashlib.sha256(raw).hexdigest()
        assert trace["calc_input_sha256"] == hashlib.sha256(
            (ROOT / "gb-calc-report/examples/reducer_example.json").read_bytes()).hexdigest()

        # 手算（本算例几何）：π/4·(25²·20+30²·60+25²·20)=19750π。
        # 两端 c=1、r=12.5 等边倒角，共去除 2π·(12.5·1²−1³/3)。
        # A 型槽棱柱近似：[(L−b)b+π(b/2)²]t1=[37·8+16π]·4。
        base = 19750 * math.pi
        chamfers = 2 * math.pi * (12.5 - 1 / 3)
        prism = (37 * 8 + 16 * math.pi) * 4
        # 槽底 z=15−4=11；曲面空隙修正：
        # ∫[-4,4] (37+2√(16−y²))·(15−√(225−y²))dy。
        # 令 y=4sinθ，利用对称性及 Simpson 算术求和，独立于建模代码。
        n = 2048
        step = (math.pi / 2) / n
        correction = 0.0
        for i in range(n + 1):
            theta = i * step
            value = (2 * (37 + 8 * math.cos(theta))
                     * (15 - math.sqrt(225 - 16 * math.sin(theta)**2))
                     * 4 * math.cos(theta))
            weight = 1 if i in (0, n) else (4 if i % 2 else 2)
            correction += weight * value * step / 3
        shaft = import_step(out / "reducer_input_shaft.step")
        # 与技能已有测试相同，OCCT 圆柱/圆头交线体积积分容许 0.03 mm³。
        assert shaft.volume == pytest.approx(base - chamfers - prism + correction, abs=0.03)
        drawing = ezdxf.readfile(out / "高速轴三视图.dxf")
        assert "细点画线" in drawing.layers
        assert list(drawing.modelspace().query('*[layer=="细点画线"]'))
        assert (out / "高速轴三视图.svg").is_file()


def test_calc_to_part_cli_rejects_missing_reference():
    with tempfile.TemporaryDirectory(prefix=".integration-tmp-", dir=ROOT) as directory:
        # 真实 CLI 拒绝未提供计算文件的 from_calc，不能生成脱离来源的模型。
        result = subprocess.run(
            [sys.executable, "calc-to-part/scripts/calc_to_part.py",
             "calc-to-part/examples/reducer_part.json", "-o", directory],
            cwd=ROOT, capture_output=True, text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", TMPDIR=directory),
        )
        assert result.returncode == 2
        assert "calc" in result.stderr
        assert not list(Path(directory).glob("*.step"))
