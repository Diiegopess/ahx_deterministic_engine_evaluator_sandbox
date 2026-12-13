from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RawConfigInput:
    source_name: str
    content: str


class ConfigSourcePort(Protocol):
    """Contrato para obtener el contenido de configuración desde una fuente externa."""

    def load_config(self) -> RawConfigInput:
        ...
