from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional, Union

from src.ports.config_source import ConfigSourcePort, RawConfigInput


class FileConfigSource(ConfigSourcePort):
    """Lee un archivo de configuración desde disco (o el primero válido en una lista/carpeta)."""

    def __init__(
        self,
        sources: Union[str, Path, Iterable[Union[str, Path]]],
        encoding: str = "utf-8",
    ) -> None:
        self.encoding = encoding
        self.candidates: List[Path] = self._normalize_candidates(sources)

    @staticmethod
    def _normalize_candidates(
        sources: Union[str, Path, Iterable[Union[str, Path]]],
    ) -> List[Path]:
        if isinstance(sources, (str, Path)):
            raw_list = [Path(sources)]
        else:
            raw_list = [Path(s) for s in sources]

        resolved: List[Path] = []
        for path in raw_list:
            if path.is_dir():
                conf_files = sorted(path.glob("*.conf"))
                resolved.extend(conf_files)
            else:
                resolved.append(path)
        return resolved

    def _resolve_target(self) -> Optional[Path]:
        for candidate in self.candidates:
            if candidate.exists() and candidate.is_file():
                return candidate
        return None

    def load_config(self) -> RawConfigInput:
        target = self._resolve_target()
        if target is None:
            checked = ", ".join(str(p) for p in self.candidates)
            raise FileNotFoundError(
                f"No se encontró un archivo de configuración válido. Rutas revisadas: {checked}"
            )
        content = target.read_text(encoding=self.encoding, errors="replace")
        return RawConfigInput(source_name=target.name, content=content)
