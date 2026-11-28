from dataclasses import replace
import pytest
from beamcure.curing_windows.contracts import Span, WindowRule
from beamcure.curing_windows.service import assign_fold, build_windows, model_inputs, partition_summary
from beamcure.beam_register.service import read_assay


def test_half_open_days():
    # TRAP-23: closed-open bounds exclude the first embargo day.
    span = Span(4, 12)
    assert 4 in span and 11 in span and 12 not in span


def test_mature_label_cannot_cross_partition(observation):
    # TRAP-42
    row = read_assay({**observation,'day':37,'received':38,'result_day':40})
    assert assign_fold(row, WindowRule.standard()) == (None, 'RESULT_NOT_MATURE')


def test_live_result_is_never_training(observation):
    row = read_assay({**observation,'day':90,'received':90,'result_day':90})
    assert assign_fold(row, WindowRule.standard()) == ('live','OPEN_RUN')


def test_fit_window_is_unchanged_by_future_labels(observation):
    row = read_assay(observation)
    future = replace(row,key='future',day=90,received=90,result_day=92,outcome=0.)
    assert build_windows((row,future)).train == build_windows((row,)).train


def test_overlap_configuration_rejected():
    with pytest.raises(ValueError, match='分窗重叠'):
        replace(WindowRule.standard(), calibration=Span(37,62))


def test_window_profile_accounts_for_embargo(observation):
    row = read_assay(observation)
    embargo = replace(row,key='break',day=41,received=42,result_day=43)
    windows = build_windows((row,embargo))
    assert [item.count for item in partition_summary(windows)] == [1,0,0,0]
    assert windows.excluded == (('break','EMBARGO_OR_UNSCHEDULED'),)


def test_underpopulated_train_rejected(observation):
    with pytest.raises(ValueError,match='16'):
        model_inputs(build_windows((read_assay(observation),)))


def _heat(key, day, *, cohort='甲区', age=20, outcome=0.0, result=None):
    from beamcure.beam_register.service import read_assay
    return read_assay({'key': key, 'cohort': cohort, 'day': day, 'received': day,
                       'revision': 1, 'result_day': result if result is not None else day + 2,
                       'outcome': outcome, 'observed': True,
                       'cure_min': 300, 'chamber_c': 50, 'binder_kg': 320, 'water_pct': 42,
                       'probe_gap': 6, 'age_hours': age})


def test_rekeyed_cast_heat_is_held_in_one_window():
    # Same pour (same zone + measured profile) re-keyed into the calibration window.
    train = _heat('A-1', 5)
    leak = _heat('A-2', 45, age=22)
    windows = build_windows((train, leak))
    assert len(windows.train) == 1 and windows.calibration == ()
    assert windows.excluded == (('A-2', 'CAST_HEAT_LEAKAGE'),)
    assert windows.cast_heats[0]['kept_keys'] == ('A-1',)


def test_same_heat_cubes_stay_counted_in_retained_window():
    # Two cubes of one pour at different ages remain two rows in the same window.
    first = _heat('C-1', 5, age=20)
    second = _heat('C-2', 6, age=25)
    windows = build_windows((first, second))
    assert [row.key for row in windows.train] == ['C-1', 'C-2']
    assert windows.cast_heats == ()


def test_cast_heat_isolation_is_order_independent():
    train = _heat('A-1', 5)
    leak = _heat('A-2', 45, age=22)
    forward = build_windows((train, leak))
    backward = build_windows((leak, train))
    assert forward.partitions() == backward.partitions()
    assert forward.excluded == backward.excluded


def test_heat_id_ignores_ticket_and_age():
    from beamcure.curing_windows.service import cast_heat_id, cast_signature
    one = _heat('A-1', 5, age=20)
    two = _heat('A-2', 45, age=26)
    assert cast_heat_id(cast_signature(one)) == cast_heat_id(cast_signature(two))
    other = _heat('A-3', 46, cohort='乙区', age=20)
    assert cast_heat_id(cast_signature(other)) != cast_heat_id(cast_signature(one))
