from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional


class JsonSchemaProvider:
    """Carga el esquema de entidades/secciones correspondiente a la plataforma activa."""

    def __init__(self, schema_path: Optional[Path] = None) -> None:
        self.schema_path = Path(schema_path) if schema_path is not None else None

    def load_schema(self, schema_path: Optional[Path] = None) -> Dict[str, Any]:
        target_path = Path(schema_path) if schema_path is not None else self.schema_path
        if target_path is None:
            raise ValueError("No se especificó una ruta de esquema para la plataforma.")
        if not target_path.exists():
            raise FileNotFoundError(f"No existe el archivo de esquema en: {target_path}")

        data = json.loads(target_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"El esquema en '{target_path}' debe ser un objeto JSON.")
        return data
    
    def get_entities_spec(self, schema_path: Optional[Path] = None) -> Dict[str, Any]:
        return self.load_schema(schema_path=schema_path)

