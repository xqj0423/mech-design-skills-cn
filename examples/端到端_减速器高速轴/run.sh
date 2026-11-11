#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
out="${1:-examples/端到端_减速器高速轴/out}"
mkdir -p "$out"

# 运动学结果格式与校核输入不同，此步单独展示，不自动转换或抄数。
"${PYTHON:-python}" reducer-course-design/scripts/kinematics.py \
  reducer-course-design/examples/single_stage_task.json \
  -o "$out/kinematics.md" --json "$out/kinematics.json"

"${PYTHON:-python}" gb-calc-report/scripts/calc_report.py \
  gb-calc-report/examples/reducer_example.json \
  -o "$out/calc_report.md" --json "$out/calc_results.json"

"${PYTHON:-python}" calc-to-part/scripts/calc_to_part.py \
  calc-to-part/examples/reducer_part.json --calc "$out/calc_results.json" -o "$out"

"${PYTHON:-python}" build123d-gb-drawing/scripts/gb_drawing.py \
  "$out/reducer_input_shaft.step" -o "$out/高速轴三视图" \
  --sheet A4 --name 减速器高速轴 --material 待确认 --drawing-no DEMO-001
