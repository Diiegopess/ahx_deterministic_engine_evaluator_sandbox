from __future__ import annotations

from typing import Any, Dict, Protocol


class ConfigParserPort(Protocol):
    """Contrato para transformar el texto crudo de una configuración en una estructura interna/AST."""

    def parse(self, raw_content: str, source_name: str = "") -> Dict[str, Any]:
        ...
