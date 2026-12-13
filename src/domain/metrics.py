### 5. `src/domain/metrics.py`

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class AuditMetrics:
    parse_ms: float = 0.0
    extract_ms: float = 0.0
    deterministic_eval_ms: float = 0.0
    total_elapsed_ms: float = 0.0
    total_controls_evaluated: int = 0
    per_control_timings: List[Dict[str, Any]] = field(default_factory=list)

    def record_control(
        self,
        rule_id: str,
        scope: str,
        status: str,
        eval_ms: float,
        items_evaluated: int,
    ) -> None:
        self.per_control_timings.append(
            {
                "rule_id": rule_id,
                "scope": scope,
                "status": status,
                "items_evaluated": items_evaluated,
                "eval_ms": round(eval_ms, 3),
            }
        )

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        for key in (
            "parse_ms",
            "extract_ms",
            "deterministic_eval_ms",
            "total_elapsed_ms",
        ):
            data[key] = round(data[key], 2)
        return data


class Stopwatch:
    def __init__(self) -> None:
        self._start = time.perf_counter()

    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._start) * 1000.0
