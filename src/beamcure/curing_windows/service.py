from bisect import bisect_right
from collections import Counter
from dataclasses import replace
from hashlib import sha256

from .contracts import Chronology, FoldSummary, WindowRule
from .readiness import formation_tail

HISTORICAL_STAGES = ('train', 'calibration', 'replay')
STAGE_LABELS = {'train': '拟合', 'calibration': '校准', 'replay': '回放', 'live': '当班'}
CAST_HEAT_LEAKAGE = 'CAST_HEAT_LEAKAGE'
RAW_KEYS = ('cure_min', 'chamber_c', 'binder_kg', 'water_pct', 'probe_gap', 'age_hours')
CORE_CAST_KEYS = ('cure_min', 'chamber_c', 'binder_kg', 'water_pct', 'probe_gap')


def cast_profile(cohort, readings, missing=()):
    """Physically identify a casting heat; per-cube age is not part of the pour.

    A partial reading cannot pin a pour down, so it is left untagged rather than
    matched on a shrunken profile that could fuse unrelated heats.
    """
    absent = frozenset(missing)
    readings = dict(zip(RAW_KEYS, readings, strict=True))
    if absent.intersection(CORE_CAST_KEYS) or any(readings[name] is None for name in CORE_CAST_KEYS):
        return cohort, ()
    return cohort, tuple((name, readings[name]) for name in CORE_CAST_KEYS)


def cast_signature(record):
    """A heat may be re-keyed; the ticket number, day and revision do not define it."""
    if any(getattr(record, name) is None for name in CORE_CAST_KEYS):
        return record.cohort, ()
    return record.cohort, tuple((name, getattr(record, name)) for name in CORE_CAST_KEYS)


def cast_heat_id(cohort, readings=None, missing=()):
    if readings is None:
        cohort, readings = cohort
    else:
        readings = cast_profile(cohort, readings, missing)[1]
    fingerprint = 'partial' if not readings else repr((cohort, readings))
    return sha256(fingerprint.encode('utf-8')).hexdigest()[:10]


def cast_heat_tag(record):
    """Stable heat label for display; partial profiles fall back to their ticket."""
    signature = cast_signature(record)
    return cast_heat_id(signature) if signature[1] else '-'


def isolate_cast_heats(divisions, quarantined):
    """Keep one casting heat in a single historical window.

    The earliest window wins because it closed first; later copies are leakage
    even when they arrive under a different ticket number. Several cubes of the
    retained heat each stay counted in that window. Returns the heat ledger so
    the workbench can show where each heat went. Heats without a complete
    profile are never matched, so partial evidence cannot quarantine a ticket.
    """
    heats = {}
    for stage in HISTORICAL_STAGES:
        for record in divisions[stage]:
            signature = cast_signature(record)
            if not signature[1]:
                continue
            heats.setdefault(signature, {}).setdefault(stage, []).append(record)
    leaking = set()
    ledger = []
    for signature in sorted(heats, key=lambda item: (item[0], repr(item[1]))):
        by_stage = heats[signature]
        stages = [stage for stage in HISTORICAL_STAGES if stage in by_stage]
        if len(stages) < 2:
            continue
        kept = by_stage[stages[0]]
        dropped = []
        for stage in stages[1:]:
            for record in by_stage[stage]:
                quarantined[record.key] = CAST_HEAT_LEAKAGE
                leaking.add(record.key)
                dropped.append(record)
        ledger.append({'heat': cast_heat_id(signature),
                       'zone': signature[0],
                       'kept_stage': STAGE_LABELS[stages[0]],
                       'kept_keys': tuple(sorted(record.key for record in kept)),
                       'dropped_stage': tuple(STAGE_LABELS[stage] for stage in stages[1:]),
                       'dropped_keys': tuple(sorted(record.key for record in dropped)),
                       'reason': CAST_HEAT_LEAKAGE})
    for stage in HISTORICAL_STAGES:
        divisions[stage] = [record for record in divisions[stage] if record.key not in leaking]
    return tuple(ledger)


def heat_destinations(windows):
    return {record.key: (cast_heat_tag(record), STAGE_LABELS[stage])
            for stage, records in windows.partitions() for record in records}


def assign_fold(record, rule):
    phases=(*rule.folds(),('live',rule.live))
    begins=tuple(period.begin for _,period in phases)
    selected=bisect_right(begins,record.day)-1
    if selected<0:
        return None,'EMBARGO_OR_UNSCHEDULED'
    name, span=phases[selected]
    if record.day not in span:
        return None,'EMBARGO_OR_UNSCHEDULED'
    if name=='live':
        return (name,'OPEN_RUN') if record.received<=rule.as_of else (None,'AFTER_SHIFT_REPORT')
    if record.result_day is None or record.received not in span or record.result_day>=span.end:
        return None,'RESULT_NOT_MATURE'
    ready = record.result_day>=record.day and record.outcome is not None
    if not ready:
        return None,'MISSING_OUTCOME'
    return (name,'LOCKED_HISTORY') if record.observed or rule.allow_censor else (None,'CENSORED_OUTCOME')


def build_windows(records, rule=None):
    local = rule or WindowRule.standard(allow_censor=False)
    divisions = {key:[] for key,_ in (*local.folds(),('live',local.live))}
    quarantined={}
    orders=tuple(records)
    for ticket in orders:
        stage, consequence=assign_fold(ticket,local)
        if stage is None:
            quarantined[ticket.key] = consequence
        else:
            divisions[stage].append(ticket)
    for source in divisions.values():
        source.sort(key=lambda receipt:(receipt.day,receipt.key))
    heats=isolate_cast_heats(divisions,quarantined)
    schedule=Chronology(*(tuple(divisions[name]) for name in ('train','calibration','replay','live')),excluded=tuple(sorted(quarantined.items())),cast_heats=heats)
    schedule.check_conservation(len(orders))
    return schedule


def partition_summary(windows):
    statistics=[]
    for label, tickets in windows.partitions():
        count=len(tickets)
        locations={entry.cohort for entry in tickets}
        unresolved=sum(entry.observed is False for entry in tickets)
        dates=tuple(entry.day for entry in tickets)
        statistics.append(FoldSummary(label,count,len(locations),unresolved,min(dates,default=None),max(dates,default=None)))
    return tuple(statistics)


def window_evidence(windows):
    short={'train':'拟合','calibration':'校准','replay':'回放','live':'当班'}
    view=[{'时段':short[row.name], '单量':row.count, '作业组':row.cohort_count, '右截尾':row.censored, '有效起点':row.first_day,'有效末日':row.last_day}
          for row in partition_summary(windows)]
    view.extend({'样本隔离':code,'单量':amount} for code,amount in Counter(reason for _,reason in windows.excluded).items())
    return view


def cast_heat_evidence(windows):
    """Show each re-keyed / split heat and the single window that retained it."""
    rows = []
    for entry in windows.cast_heats:
        rows.append({'浇次': entry['heat'], '作业区': entry['zone'],
                     '留用窗': entry['kept_stage'], '留用单号': '、'.join(entry['kept_keys']),
                     '移出窗': '、'.join(entry['dropped_stage']), '移出单号': '、'.join(entry['dropped_keys']),
                     '原因': entry['reason']})
    return rows


def destination_evidence(windows):
    """One row per retained ticket so the desk can cross-check heat destinations."""
    rows = []
    for stage, records in windows.partitions():
        for record in records:
            rows.append({'单号': record.key, '作业区': record.cohort, '分窗': STAGE_LABELS[stage],
                         '浇次': cast_heat_tag(record)})
    for key, reason in windows.excluded:
        rows.append({'单号': key, '作业区': '', '分窗': '隔离', '浇次': '', '原因': reason})
    return sorted(rows, key=lambda row: (row['单号'], row['分窗']))


def model_inputs(windows):
    history=windows.train
    if len(history)<16:
        raise ValueError('蒸养保温至少需要 16 张成熟历史单据')
    minimum={'calibration':4,'replay':2,'live':1}
    for field,value in windows.partitions():
        if field in minimum and len(value)<minimum[field]:
            raise ValueError(f'蒸养保温的 {field} 窗内单据不足 {minimum[field]} 条')
    return tuple(item.key for item in history)


def readiness_evidence(windows, as_of=96):
    report=formation_tail(windows, replace(WindowRule.standard(), as_of=as_of))
    return sorted(report,key=lambda entry:(entry['交班段'],-entry['有效单'],entry['来源']))
