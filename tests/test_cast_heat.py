from dataclasses import replace

import pytest

from beamcure.beam_register.service import load_samples, read_assay
from beamcure.curing_windows.service import (build_windows, cast_heat_evidence, destination_evidence,
                                             heat_destinations)
from beamcure.pipeline import execute


def _record(key, day, *, cohort='甲区', outcome=0.0, result=None, age=20, probe=6,
            cure=300, chamber=50, binder=320, water=42, received=None):
    return read_assay({'key': key, 'cohort': cohort, 'day': day,
                       'received': received if received is not None else day,
                       'revision': 1, 'result_day': result if result is not None else day + 2,
                       'outcome': outcome, 'observed': True,
                       'cure_min': cure, 'chamber_c': chamber, 'binder_kg': binder,
                       'water_pct': water, 'probe_gap': probe, 'age_hours': age})


def test_rekeyed_heat_moves_out_of_later_window():
    # TRAP: same pour re-keyed into a later historical window is leakage.
    retained = _record('A-1', 5)
    rekeyed = _record('A-2', 45, age=23, outcome=1.0)
    windows = build_windows((retained, rekeyed))
    assert [row.key for row in windows.train] == ['A-1']
    assert windows.calibration == ()
    assert windows.excluded == (('A-2', 'CAST_HEAT_LEAKAGE'),)
    ledger = cast_heat_evidence(windows)
    assert ledger[0]['留用单号'] == 'A-1' and ledger[0]['移出单号'] == 'A-2'
    assert ledger[0]['留用窗'] == '拟合' and ledger[0]['移出窗'] == '校准'


def test_same_heat_cubes_each_count_in_retained_window():
    first = _record('C-1', 5, age=20)
    second = _record('C-2', 6, age=26)
    windows = build_windows((first, second))
    assert [row.key for row in windows.train] == ['C-1', 'C-2']
    assert windows.cast_heats == ()
    assert heat_destinations(windows)['C-1'][0] == heat_destinations(windows)['C-2'][0]


def test_partial_profile_is_never_quarantined():
    complete = _record('P-1', 5)
    partial = _record('P-2', 45, age=23)
    partial = replace(partial, binder_kg=None)
    windows = build_windows((complete, partial))
    assert {row.key for row in windows.train} == {'P-1'}
    assert {row.key for row in windows.calibration} == {'P-2'}
    assert windows.excluded == ()


def test_heat_destination_is_order_independent():
    docs = (_record('A-1', 5), _record('A-2', 45, age=23), _record('B-1', 65))
    forward = build_windows(docs)
    backward = build_windows(tuple(reversed(docs)))
    assert forward.partitions() == backward.partitions()
    assert forward.excluded == backward.excluded
    assert destination_evidence(forward) == destination_evidence(backward)


def test_late_result_does_not_enter_closed_window():
    # TRAP-42: a result maturing after the window close never backfills it.
    late = _record('L-1', 37, result=40)
    windows = build_windows((late,))
    assert windows.train == () and windows.excluded == (('L-1', 'RESULT_NOT_MATURE'),)


def test_zone_missing_a_class_routes_to_manual_review_without_spending_capacity():
    from beamcure.pipeline import open_fixture
    fixture = open_fixture()
    rows = []
    for raw in fixture['records']:
        row = dict(raw)
        # 蒸养线二's calibration window ends up with a single class -> no slope.
        if row['cohort'] == '蒸养线二' and 42 <= row['day'] < 62 and row['outcome'] is not None:
            row['outcome'] = 0.0
        rows.append(row)
    report = execute(rows, capacity=9)
    book = {item['作业区']: item for item in report['sections'][4]['records'] if '作业区' in item}
    assert book['蒸养线二']['校准方式'] == '人工复核（缺一类实绩）'
    assert book['蒸养线二']['斜率'] is None
    assert book['冬季棚线']['校准方式'] == '试块校准'
    flagged = [row for row in report['rows']
               if row['zone'] == '蒸养线二' and row['reason'] == 'INSUFFICIENT_CALIBRATION']
    assert flagged and all(row['state'] == '人工判读' for row in flagged)
    spent = sum(item['cost'] for item in report['rows'] if item['state'] == '已分派')
    assert spent + report['metrics'][-1]['value'] == 9


def test_retained_sample_set_drives_features_and_calibration():
    leaked = _record('S-1', 5)
    leak = _record('S-2', 45, age=23)
    windows = build_windows((leaked, leak))
    assert len(windows.train) == 1
    assert all(row.key != 'S-2' for _, rows in windows.partitions() for row in rows)


def test_reissued_docket_cost_matches_dispatched_capacity():
    from beamcure.pipeline import open_fixture
    fixture = open_fixture()
    for capacity in (1, 6, 12, 33):
        report = execute(fixture['records'], capacity=capacity)
        spent = sum(row['cost'] for row in report['rows'] if row['state'] == '已分派')
        docket_cost = sum(row['用量'] for row in report['sections'][6]['repress_rows'])
        balance = report['metrics'][-1]['value']
        assert docket_cost == spent
        assert spent + balance == capacity


def test_leak_removal_from_calibration_is_reflected_in_sample_set():
    from beamcure.pipeline import open_fixture
    fixture = open_fixture()
    report = execute(fixture['records'])
    leaked_keys = {key for item in report['sections'][1]['cast_heat_rows']
                   for key in item['移出单号'].split('、') if key}
    assert leaked_keys
    assert leaked_keys.isdisjoint({row['key'] for row in report['rows']})
    isolated = {item['单号']: item['原因'] for item in report['sections'][1]['destination_rows']
                if item['分窗'] == '隔离'}
    assert leaked_keys <= set(isolated)
    assert all(isolated[key] == 'CAST_HEAT_LEAKAGE' for key in leaked_keys)
