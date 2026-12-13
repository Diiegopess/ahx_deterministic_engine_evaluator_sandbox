from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Union

from src.ports.rule_provider import RuleProviderPort


class JsonRuleProvider(RuleProviderPort):
    """Carga reglas de evaluación desde uno o varios archivos JSON en disco."""

    def __init__(
        self,
        rule_paths: Union[str, Path, Iterable[Union[str, Path]]],
        encoding: str = "utf-8",
    ) -> None:
        self.encoding = encoding
        if isinstance(rule_paths, (str, Path)):
            self.rule_paths: List[Path] = [Path(rule_paths)]
        else:
            self.rule_paths = [Path(p) for p in rule_paths]

    def get_rules(self) -> List[Dict[str, Any]]:
        rules: List[Dict[str, Any]] = []

        for path in self.rule_paths:
            if not path.exists() or not path.is_file():
                continue
            with path.open("r", encoding=self.encoding) as f:
                payload = json.load(f)

            extracted = self._extract_rules_from_payload(payload)
            rules.extend(extracted)

        return rules

    @staticmethod
    def _extract_rules_from_payload(payload: Any) -> List[Dict[str, Any]]:
        if isinstance(payload, list):
            return [r for r in payload if isinstance(r, dict)]
        if isinstance(payload, dict):
            for key in ("rules", "controls", "benchmarks", "items"):
                if isinstance(payload.get(key), list):
                    return [r for r in payload[key] if isinstance(r, dict)]
            if "id" in payload and ("checks" in payload or "entity" in payload):
                return [payload]
        return []
