from __future__ import annotations

from typing import Any, Dict, List, Protocol


class RuleProviderPort(Protocol):
    """Contrato para proveer las reglas o benchmarks de evaluación."""

    def get_rules(self) -> List[Dict[str, Any]]:
        ...
