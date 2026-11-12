"""直齿轮、轴承座的手算、入口拒绝与真实 STEP 回读。"""
import copy
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest
from build123d import import_step

ROOT = Path(__file__).resolve().parents[1]
module_spec = importlib.util.spec_from_file_location('calc_to_part_extended', ROOT / 'scripts/calc_to_part.py')
ctp = importlib.util.module_from_spec(module_spec)
sys.modules[module_spec.name] = ctp
module_spec.loader.exec_module(ctp)


def dim(value):
    return dict(value=value, unit='mm', source='测试几何假设，非标准值', status='示例假设')


@pytest.fixture
def gear_data():
    return (json.loads((ROOT / 'examples/reducer_pinion.json').read_text(encoding='utf-8')),
            json.loads((ROOT / 'examples/reducer_results.json').read_text(encoding='utf-8')))


@pytest.fixture
def housing_data():
    return (json.loads((ROOT / 'examples/reducer_bearing_housing.json').read_text(encoding='utf-8')),
            json.loads((ROOT / 'examples/reducer_results.json').read_text(encoding='utf-8')))


def test_gear_resolution_and_geometry(gear_data):
    spec, calc = gear_data
    spec.pop('keyway')
    part = ctp.resolve(spec, calc)
    d = part.dimensions
    # 手算：d=2.5×24=60；da=60+2×2.5=65；df=60−2.5×2.5=53.75；db=60cos20°。
    for name, expected in dict(module=2.5, teeth=24, pitch_diameter=60, tip_diameter=65,
                                root_diameter=53.75, base_diameter=60 * math.cos(math.radians(20)),
                                face_width=60, bore=30).items():
        assert d[name].value == pytest.approx(expected)
    assert d['module'].origin == dict(kind='calc', check_id='gear-bending-pinion', name='m')
    assert d['face_width'].origin['name'] == 'b'
    assert d['pitch_diameter_input'].origin['name'] == 'd1'
    assert d['bore'].origin['check_id'] == 'shaft-input-estimate'
    assert d['teeth'].origin['kind'] == 'derived'
    assert part.input_sha256 == calc['input_sha256']
    assert {'gear-contact', 'gear-bending-pinion'} <= part.linked_checks.keys()
    model = ctp.build_models(part)[part.name]
    # 手算界限：根圆环 π[(53.75/2)²−15²]×60 < V < 顶圆环 π[(65/2)²−15²]×60。
    assert math.pi * ((53.75 / 2)**2 - 15**2) * 60 < model.volume
    assert model.volume < math.pi * ((65 / 2)**2 - 15**2) * 60
    # 偶数24齿，0齿朝+X，顶圆直径65，轴向从0至60。
    box = model.bounding_box()
    assert (box.min.X, box.max.X, box.size.Y, box.min.Z, box.max.Z) == pytest.approx(
        (-32.5, 32.5, 65, 0, 60), abs=1e-6)
    assert model.is_valid and len(model.solids()) == 1
    # 分度圆半齿角 π/(2×24)=3.75°；0°齿内，7.5°齿槽内。
    assert model.is_inside((30, 0, 30))
    assert not model.is_inside((30 * math.cos(math.pi / 24), 30 * math.sin(math.pi / 24), 30))


def test_gear_keyway_and_default_angle(gear_data):
    spec, calc = gear_data
    spec.pop('pressure_angle_deg')
    spec['keyway']['b'] = {'from_key_table': True}
    part = ctp.resolve(spec, calc)
    dims = part.dimensions
    assert dims['pressure_angle_deg'].value == 20  # 明确的教学假设，不是已核对标准值。
    assert dims['pressure_angle_deg'].status == '示例假设'
    assert '未对照' in dims['pressure_angle_deg'].source
    # CSV (22,30]：b=8，t2=3.3；长度取全齿宽60。
    assert (dims['keyway.b'].value, dims['keyway.t2'].value, dims['keyway.length'].value) == (8, 3.3, 60)
    assert dims['keyway.t2'].origin['column'] == 't2'
    assert dims['keyway.t2'].origin['row'] == 7
    assert dims['keyway.t2'].status == '已核对（公开复现表）'
    assert part.tables['keys_gbt1095.csv'] == hashlib.sha256((ctp.DATA / 'keys_gbt1095.csv').read_bytes()).hexdigest()
    model = ctp.build_models(part)[part.name]
    plain_spec = copy.deepcopy(spec)
    plain_spec.pop('keyway')
    plain = ctp.build_models(ctp.resolve(plain_spec, calc))[part.name]
    # 平底槽矩形截面 8×(15+3.3)，扣掉与孔相交的部分。
    # ∫[-4,4]√(15²−x²)dx = 4√209+225asin(4/15)，轴长60。
    removed = (8 * 18.3 - 4 * math.sqrt(209) - 225 * math.asin(4 / 15)) * 60
    assert plain.volume - model.volume == pytest.approx(removed, abs=0.03)
    assert not model.is_inside((0, 18, 30))
    assert model.is_inside((0, 19, 30))


@pytest.mark.parametrize('field,value,message', [
    ('module', 0, '必须为正'), ('module', float('inf'), '有限数值'),
    ('face_width', -1, '必须为正'), ('bore', 53.75, '齿根圆'),
    ('bore', 54, '齿根圆'), ('pressure_angle_deg', 45, '小于 45'),
    ('pressure_angle_deg', 0, '必须为正'), ('pressure_angle_deg', float('nan'), '有限数值'),
    ('teeth', 5, '>= 6'), ('teeth', 24.5, '记录必须|整数'),
    ('teeth', True, '记录必须|整数'), ('pitch_diameter', 61, '必须为整数'),
    ('bore', True, '有限数值'),
])
def test_gear_invalid_input(gear_data, field, value, message):
    spec, calc = gear_data
    spec[field] = value if field == 'teeth' else dim(value)
    if field == 'pressure_angle_deg':
        spec[field]['unit'] = 'deg'
    with pytest.raises(ValueError, match=message):
        ctp.resolve(spec, calc)


def test_gear_explicit_teeth_and_tolerance(gear_data):
    spec, calc = gear_data
    spec['teeth'] = 24
    assert ctp.resolve(spec, calc).dimensions['teeth'].value == 24
    spec['teeth'] = 25
    with pytest.raises(ValueError, match=r'module \* teeth'):
        ctp.resolve(spec, calc)
    spec.pop('teeth')
    spec['pitch_diameter'] = dim(60 + 1e-10)
    # (60+1e-10)/2.5=24+4e-11，在1e-9整数容差内。
    assert ctp.resolve(spec, calc).dimensions['teeth'].value == 24
    spec.pop('pitch_diameter')
    with pytest.raises(ValueError, match='必须给出 pitch_diameter'):
        ctp.resolve(spec, calc)
    spec['teeth'] = 24
    assert ctp.resolve(spec, calc).dimensions['pitch_diameter'].value == 60


def test_inferred_teeth_calc_quotient_tolerance(gear_data):
    spec, calc = gear_data
    spec['module'] = dim(2.5)
    spec['face_width'] = {'from_calc': 'gear-contact.b'}
    # (60+2e-9)/2.5=24+8e-10，在规定的1e-9整数容差内。
    next(c for c in calc['input']['checks'] if c['id'] == 'gear-contact')['inputs']['d1'] = dim(60 + 2e-9)
    assert ctp.resolve(spec, calc).dimensions['teeth'].value == 24


@pytest.mark.parametrize('check_id,field,value', [
    ('gear-contact', 'b', 59), ('gear-contact', 'd1', 62.5),
    ('gear-bending-pinion', 'b', 59), ('gear-bending-pinion', 'd1', 62.5),
])
def test_linked_gear_checks_must_agree(gear_data, check_id, field, value):
    spec, calc = gear_data
    next(c for c in calc['input']['checks'] if c['id'] == check_id)['inputs'][field] = dim(value)
    with pytest.raises(ValueError, match='不一致|必须为整数'):
        ctp.resolve(spec, calc)


@pytest.mark.parametrize('field,value,message', [
    ('t2', 15, 'bore/2'), ('t2', 7, '小于键高'), ('b', 30, '小于 bore'),
    ('length', 45, '等于 face_width'), ('length', 61, '等于 face_width'),
    ('t2', 12, '齿根圆内'),
])
def test_gear_invalid_keyway(gear_data, field, value, message):
    spec, calc = gear_data
    if value == 7:
        spec['keyway']['h'] = dim(7)
    spec['keyway'][field] = dim(value)
    with pytest.raises(ValueError, match=message):
        ctp.resolve(spec, calc)


@pytest.mark.parametrize('field,value', [('b', 9), ('d', 29)])
def test_key_check_mismatch(gear_data, field, value):
    spec, calc = gear_data
    key = next(c for c in calc['input']['checks'] if c['id'] == 'key-input')
    if field == 'b':
        spec['keyway']['b'] = {'from_key_table': True}
        # 同时引用 L 才关联该键校核；取60以满足全齿宽规则。
        key['inputs']['L'] = dim(60)
        spec['keyway']['length'] = {'from_calc': 'key-input.L'}
    key['inputs'][field] = dim(value)
    with pytest.raises(ValueError, match=f'key-input.{field} 与实际'):
        ctp.resolve(spec, calc)


def test_gear_missing_reference_and_fail(gear_data):
    spec, calc = gear_data
    spec['module'] = {'from_calc': 'missing.m'}
    with pytest.raises(ValueError, match='缺少 calc id'):
        ctp.resolve(spec, calc)
    spec['module'] = {'from_calc': 'gear-bending-pinion.m'}
    next(r for r in calc['results'] if r['id'] == 'gear-bending-pinion')['status'] = 'FAIL'
    with pytest.raises(ValueError, match='FAIL'):
        ctp.resolve(spec, calc)
    assert ctp.resolve(spec, calc, allow_fail=True).linked_checks['gear-bending-pinion']['allow_fail']


def test_housing_table_and_volume(housing_data):
    spec, calc = housing_data
    part = ctp.resolve(spec, calc)
    d = part.dimensions
    # 6206表尺寸 d=30，D=62，B=16；座孔等于D，轴颈等于d。
    assert [d[f'bearing.{k}'].value for k in ('d', 'D', 'B')] == [30, 62, 16]
    assert d['shaft_d'].value == 30 and d['seat_bore'].value == 62
    for k in ('d', 'D', 'B'):
        assert d[f'bearing.{k}'].status == '已核对（公开复现表）'
        assert d[f'bearing.{k}'].origin == dict(kind='table', file='bearings_gbt276.csv', row=3, column=k, size='6206')
    assert part.tables['bearings_gbt276.csv'] == hashlib.sha256((ctp.DATA / 'bearings_gbt276.csv').read_bytes()).hexdigest()
    model = ctp.build_models(part)[part.name]
    # 手算：底板140×110×12 + 凸台π40²×20（仅板面以上，不重复计板内圆柱）
    # −座孔π31²×(12+20) −4个安装孔π5²×12（仅贯穿底板）。
    expected = 140 * 110 * 12 + math.pi * 40**2 * 20 - math.pi * 31**2 * 32 - 4 * math.pi * 5**2 * 12
    assert model.volume == pytest.approx(expected, rel=1e-10)
    assert (model.bounding_box().size.X, model.bounding_box().size.Y, model.bounding_box().size.Z) == pytest.approx((140, 110, 32))
    assert not model.is_inside((0, 0, 6)) and not model.is_inside((0, 0, 22))
    assert model.is_inside((35, 0, 22))
    assert not model.is_inside((55, 40, 6))  # 孔中心 (140/2−15,110/2−15)=(55,40)。
    spec['bearing'] = '6206'
    spec.pop('shaft_d')
    assert ctp.resolve(spec).dimensions['seat_bore'].value == 62


@pytest.mark.parametrize('field,value,message', [
    ('shaft_d', 25, 'shaft_d'), ('boss_od', 62, '大于 bearing.D'),
    ('boss_od', 61, '大于 bearing.D'), ('boss_height', 15, '>= bearing.B'),
    ('boss_od', 111, '底板短边'), ('mount_inset', 5, '底板内'),
    ('mount_inset', 51, '底板内'), ('mount_inset', 35, '避开凸台'),
    ('mount_hole_d', 31, '底板内'), ('base_thickness', 0, '必须为正'),
    ('base_width', float('nan'), '有限数值'),
])
def test_housing_invalid_input(housing_data, field, value, message):
    spec, calc = housing_data
    spec[field] = dim(value)
    with pytest.raises(ValueError, match=message):
        ctp.resolve(spec, calc)


def test_unknown_bearing_and_height_boundary(housing_data):
    spec, calc = housing_data
    spec['boss_height'] = dim(16)  # 凸台恰等于轴承宽16，可接受。
    assert ctp.resolve(spec, calc).dimensions['boss_height'].value == 16
    spec['bearing'] = {'from_bearing_table': '9999'}
    with pytest.raises(ValueError, match='未知轴承'):
        ctp.resolve(spec, calc)


@pytest.mark.parametrize('example', ['reducer_pinion', 'reducer_bearing_housing'])
def test_new_part_cli_and_step(example, tmp_path):
    spec_file = ROOT / f'examples/{example}.json'
    calc_file = ROOT / 'examples/reducer_results.json'
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/calc_to_part.py'), str(spec_file),
                             '--calc', str(calc_file), '-o', str(tmp_path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    step = import_step(tmp_path / f'{example}.step')
    assert step.is_valid and len(step.solids()) == 1
    assert len(list(tmp_path.glob('*.step'))) == 1
    trace = json.loads((tmp_path / f'{example}.trace.json').read_text(encoding='utf-8'))
    assert trace['script_version'] == '1.1.0'
    assert trace['calc_results_sha256'] == hashlib.sha256(calc_file.read_bytes()).hexdigest()
    assert trace['spec_sha256'] == hashlib.sha256(spec_file.read_bytes()).hexdigest()
    assert trace['calc_input_sha256'] == json.loads(calc_file.read_text())['input_sha256']
    assert '+Z' in trace['axis_convention']
    for dim_record in trace['dimensions'].values():
        assert {'value', 'unit', 'source', 'status', 'origin'} <= dim_record.keys()
    text = (tmp_path / '尺寸来源表.md').read_text(encoding='utf-8')
    assert example in text and trace['calc_input_sha256'] in text
    assert '已核对（公开复现表）' in text and '示例假设' in text


def test_explicit_teeth_record_and_full_length_keyway(gear_data):
    spec, calc = gear_data
    spec['teeth'] = dict(value=24, unit='1', source='教学齿数假设', status='示例假设')
    spec['bore'] = {'from_calc': 'key-input.d'}
    spec['keyway'].update(h={'from_key_table': True}, length={'from_calc': 'key-input.L'})
    next(c for c in calc['input']['checks'] if c['id'] == 'key-input')['inputs']['L'] = dim(60)
    part = ctp.resolve(spec, calc)
    # 本例h=7来自CSV；全宽槽60来自校核L=60，d=30来自同一键校核。
    assert part.dimensions['keyway.h'].value == 7
    assert part.dimensions['keyway.length'].value == 60
    assert part.dimensions['bore'].value == 30
    spec['teeth']['value'] = 24.0
    with pytest.raises(ValueError, match='teeth 必须为整数'):
        ctp.resolve(spec, calc)


def test_explicit_shaft_type_regression():
    spec = json.loads((ROOT / 'examples/reducer_part.json').read_text(encoding='utf-8'))
    calc = json.loads((ROOT / 'examples/reducer_results.json').read_text(encoding='utf-8'))
    default = ctp.resolve(spec, calc)
    spec['part_type'] = 'stepped_shaft'
    explicit = ctp.resolve(spec, calc)
    # 原算例轴径30、键宽8；显式/缺省类型得到同一组尺寸。
    assert default.segments[1].diameter_mm.value == explicit.segments[1].diameter_mm.value == 30
    assert default.keyways[0].b.value == explicit.keyways[0].b.value == 8


@pytest.mark.parametrize('example,check_id', [('reducer_pinion', 'gear-contact'),
                                             ('reducer_bearing_housing', 'shaft-input-estimate')])
def test_new_part_cli_fail_override(example, check_id, tmp_path):
    calc = json.loads((ROOT / 'examples/reducer_results.json').read_text(encoding='utf-8'))
    next(r for r in calc['results'] if r['id'] == check_id)['status'] = 'FAIL'
    calc_file = tmp_path / 'calc.json'
    calc_file.write_text(json.dumps(calc, ensure_ascii=False), encoding='utf-8')
    outdir = tmp_path / 'out'
    cmd = [sys.executable, str(ROOT / 'scripts/calc_to_part.py'), str(ROOT / f'examples/{example}.json'),
           '--calc', str(calc_file), '-o', str(outdir)]
    refused = subprocess.run(cmd, capture_output=True, text=True)
    assert refused.returncode == 2 and 'FAIL' in refused.stderr
    assert not outdir.exists()
    accepted = subprocess.run([*cmd, '--allow-fail'], capture_output=True, text=True)
    assert accepted.returncode == 0, accepted.stderr
    trace = json.loads((outdir / f'{example}.trace.json').read_text(encoding='utf-8'))
    assert trace['linked_checks'][check_id] == dict(status='FAIL', allow_fail=True,
                                                   warnings=next(r for r in calc['results'] if r['id'] == check_id).get('warnings', []))
