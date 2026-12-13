from __future__ import annotations

from typing import Any, Dict, Protocol


class SchemaProviderPort(Protocol):
    """Contrato para proveer el mapa de entidades, secciones, alias y valores por defecto."""

    def get_entities_spec(self) -> Dict[str, Any]:
        ...
