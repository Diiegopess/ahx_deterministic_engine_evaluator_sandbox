from __future__ import annotations

from typing import Any, Dict, List, Protocol

from src.domain.models import DeviceContext


class EntitySynthesizerPort(Protocol):
    """Puerto opcional para sintetizar entidades derivadas o virtuales por ámbito."""

    def synthesize_by_scope(
        self,
        extracted_by_scope: Dict[str, Dict[str, List[Dict[str, Any]]]],
        parsed_ast: Dict[str, Any],
        device: DeviceContext,
    ) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
        ...
