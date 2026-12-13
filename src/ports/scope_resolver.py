from __future__ import annotations

from typing import Any, Dict, Protocol

from src.domain.models import DeviceContext


class ScopeResolverPort(Protocol):
    """Contrato agnóstico para construir el DeviceContext con sus ámbitos e interfaces."""

    def resolve_device_context(
        self,
        parsed_ast: Dict[str, Any],
        source_name: str = "",
    ) -> DeviceContext:
        ...
