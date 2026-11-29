"""Canonical integer reference for the serialized C11 node API."""
from dataclasses import dataclass
from enum import IntEnum

from .core import UINT32_MAX

INT32_MAX = (1 << 31) - 1
UINT64_MAX = (1 << 64) - 1
QUEUE_CAPACITY = 4
CREDIT_PER_UNIT = 1000


class Frame(IntEnum):
    NONE = 0
    CANDIDATE = 1
    WITNESS = 2


@dataclass(frozen=True)
class Config:
    burst: tuple[int, int, int]
    per_second: tuple[int, int, int]
    min_sample_ms: int
    trigger_mC: int
    ack_timeout_ms: int


@dataclass(frozen=True)
class Sample:
    time_ms: int
    value_mC: int


@dataclass(frozen=True)
class Tx:
    kind: Frame
    id: int
    grant_id: int
    sample: Sample
    bytes: int
    airtime_us: int


class Node:
    def __init__(self, config: Config, raw_ms: int):
        self.config = config
        self.credit = [burst * CREDIT_PER_UNIT for burst in config.burst]
        self.raw_ms = self.now_ms = raw_ms
        self.last_sample_ms = None
        self.candidate_base_mC = None
        self.queue: list[Sample] = []
        self.dropped = self.last_grant_id = self.last_tx_id = 0
        self.grant_until_ms = self.ack_until_ms = 0
        self.grant_sample = None
        self.awaiting = Frame.NONE

    def tick(self, raw_ms: int) -> bool:
        elapsed = (raw_ms - self.raw_ms) & UINT32_MAX
        if elapsed > INT32_MAX or self.now_ms + elapsed > UINT64_MAX - UINT32_MAX:
            return False
        self.raw_ms = raw_ms
        self.now_ms += elapsed
        self.credit = [
            min(burst * CREDIT_PER_UNIT, credit + elapsed * rate)
            for burst, credit, rate in zip(self.config.burst, self.credit, self.config.per_second)
        ]
        if self.grant_until_ms <= self.now_ms:
            self.grant_until_ms = 0
            self.grant_sample = None
        if self.ack_until_ms <= self.now_ms:
            self.ack_until_ms = 0
            self.awaiting = Frame.NONE
        return True

    def sample(self, raw_ms: int, value_mC: int) -> bool:
        if not self.tick(raw_ms):
            return False
        if self.last_sample_ms is not None and self.now_ms - self.last_sample_ms < self.config.min_sample_ms:
            return False
        sample = Sample(self.now_ms, value_mC)
        self.last_sample_ms = self.now_ms
        if self.grant_until_ms and self.grant_sample is None:
            self.grant_sample = sample
        if self.candidate_base_mC is None or abs(value_mC - self.candidate_base_mC) >= self.config.trigger_mC:
            if len(self.queue) < QUEUE_CAPACITY:
                self.queue.append(sample)
                self.candidate_base_mC = value_mC
            else:
                self.dropped = min(UINT32_MAX, self.dropped + 1)
        return True

    def grant(self, raw_ms: int, grant_id: int, expires_raw_ms: int) -> bool:
        if not self.tick(raw_ms) or self.grant_until_ms or self.awaiting == Frame.WITNESS:
            return False
        ttl_ms = (expires_raw_ms - raw_ms) & UINT32_MAX
        if grant_id <= self.last_grant_id or not 0 < ttl_ms <= INT32_MAX:
            return False
        self.last_grant_id = grant_id
        self.grant_until_ms = self.now_ms + ttl_ms
        return True

    def ready(self, raw_ms: int) -> Frame:
        if not self.tick(raw_ms) or self.awaiting or self.last_tx_id == UINT32_MAX:
            return Frame.NONE
        if self.grant_sample is not None:
            return Frame.WITNESS
        return Frame.CANDIDATE if self.queue else Frame.NONE

    def admit(self, raw_ms: int, expected: Frame, bytes_: int, airtime_us: int) -> Tx | None:
        kind = self.ready(raw_ms)
        if not kind or kind != expected or not (bytes_ and airtime_us and self.config.ack_timeout_ms):
            return None
        cost = (CREDIT_PER_UNIT, bytes_ * CREDIT_PER_UNIT, airtime_us * CREDIT_PER_UNIT)
        if any(charge > credit for charge, credit in zip(cost, self.credit)):
            return None
        self.credit = [credit - charge for credit, charge in zip(self.credit, cost)]
        self.last_tx_id += 1
        self.awaiting = kind
        self.ack_until_ms = self.now_ms + self.config.ack_timeout_ms
        grant_id = 0
        if kind == Frame.WITNESS:
            sample = self.grant_sample
            grant_id = self.last_grant_id
            self.ack_until_ms = min(self.ack_until_ms, self.grant_until_ms)
            self.grant_until_ms = 0
            self.grant_sample = None
        else:
            sample = self.queue.pop(0)
        return Tx(kind, self.last_tx_id, grant_id, sample, bytes_, airtime_us)

    def ack(self, raw_ms: int, tx_id: int) -> bool:
        if not self.tick(raw_ms) or not self.awaiting or tx_id != self.last_tx_id:
            return False
        self.awaiting = Frame.NONE
        self.ack_until_ms = 0
        return True
