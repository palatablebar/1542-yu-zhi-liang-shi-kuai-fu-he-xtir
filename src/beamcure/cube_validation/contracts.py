from dataclasses import dataclass
from ..strength_classifier.contracts import Prediction

RISK_MODE = True


@dataclass(frozen=True, slots=True)
class Verification:
    method: str
    parameters: tuple
    size: int
    positives: int | None

    def __post_init__(self):
        if self.size < 0 or self.positives is not None and not 0 <= self.positives <= self.size:
            raise ValueError('校准回查计数失衡')


@dataclass(frozen=True, slots=True)
class ZoneVerification:
    cohort: str
    anchor: Verification
    positives: int
    negatives: int

    def __post_init__(self):
        if self.anchor.positives is not None and self.anchor.positives != self.positives:
            raise ValueError('分区校准阳性计数不符')
        if self.positives < 0 or self.negatives < 0:
            raise ValueError('分区实绩计数为负')

    @property
    def missing_class(self):
        return self.positives == 0 or self.negatives == 0

    @property
    def label(self):
        if self.missing_class:
            return '人工复核（缺一类实绩）'
        if not self.anchor.parameters:
            return '人工复核（校准量不足）'
        return '试块校准'


@dataclass(frozen=True, slots=True)
class CalibrationBook:
    zones: tuple[ZoneVerification, ...]
    fallback: Verification

    def __post_init__(self):
        names = tuple(zone.cohort for zone in self.zones)
        if len(set(names)) != len(names):
            raise ValueError('分区校准表存在重复作业区')

    @property
    def method(self):
        return 'zone_press_scale' if any(zone.anchor.parameters for zone in self.zones) else 'sparse-risk'

    def zone(self, cohort):
        for zone in self.zones:
            if zone.cohort == cohort:
                return zone
        return None

    def anchor_for(self, cohort):
        found = self.zone(cohort)
        return self.fallback if found is None else found.anchor

    def uncertain_zone(self, cohort):
        found = self.zone(cohort)
        return found is None or not found.anchor.parameters


@dataclass(frozen=True, slots=True)
class Assessment:
    raw: Prediction
    estimate: float
    lower: float | None
    upper: float | None
    uncertain: bool


@dataclass(frozen=True, slots=True)
class CalibrationRow:
    index: int
    predicted: float | None
    observed: float | None
    count: int


@dataclass(frozen=True, slots=True)
class ModelReport:
    status: str
    count: int
    mae: float | None
    error: float | None
    buckets: tuple[CalibrationRow, ...]
    auxiliary: int | float | None
