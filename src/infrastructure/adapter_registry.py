from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Type

from src.infrastructure.fortinet.fortigate.fortigate_integration import FortiGateIntegration, PlatformBundle


class PlatformIntegrationProtocol:
    """Contrato esperado para integraciones de plataforma/dispositivo."""

    platform_id: str
    vendor: str
    os_family: str

    @classmethod
    def default_schema_path(cls) -> Path:
        raise NotImplementedError

    @classmethod
    def supports(cls, raw_content: str, source_name: str = "") -> bool:
        raise NotImplementedError

    @classmethod
    def build_bundle(
        cls,
        entities_spec: Optional[Dict[str, Any]] = None,
        schema_path: Optional[Path] = None,
    ) -> PlatformBundle:
        raise NotImplementedError


class AdapterRegistry:
    """Resuelve qué integración/adaptadores aplicar según el archivo o plataforma."""

    def __init__(
        self,
        integrations: Optional[List[Type[PlatformIntegrationProtocol]]] = None,
    ) -> None:
        self._integrations: List[Type[PlatformIntegrationProtocol]] = list(
            integrations if integrations is not None else [FortiGateIntegration]
        )

    def register(self, integration_cls: Type[PlatformIntegrationProtocol], prepend: bool = False) -> None:
        if integration_cls in self._integrations:
            return
        if prepend:
            self._integrations.insert(0, integration_cls)
        else:
            self._integrations.append(integration_cls)

    def list_platforms(self) -> List[str]:
        return [str(getattr(cls, "platform_id", "")).strip() for cls in self._integrations]

    def get_integration(self, platform_id: str) -> Type[PlatformIntegrationProtocol]:
        target = str(platform_id or "").strip().lower()
        for cls in self._integrations:
            if str(getattr(cls, "platform_id", "")).strip().lower() == target:
                return cls
        raise KeyError(f"Plataforma no registrada en AdapterRegistry: '{platform_id}'")

    def detect_platform(self, raw_content: str, source_name: str = "") -> str:
        name_low = str(source_name or "").lower()
        for cls in self._integrations:
            pid = str(getattr(cls, "platform_id", "")).strip().lower()
            if pid and (f"/{pid}/" in name_low or f"\\{pid}\\" in name_low or name_low.startswith(f"{pid}_")):
                return pid

        for cls in self._integrations:
            if cls.supports(raw_content=raw_content, source_name=source_name):
                return str(getattr(cls, "platform_id", "")).strip().lower()

        return FortiGateIntegration.platform_id

    def get_schema_path(self, platform_id: str, override_path: Optional[Path] = None) -> Path:
        if override_path:
            return Path(override_path)
        integration_cls = self.get_integration(platform_id)
        return Path(integration_cls.default_schema_path())

    def build_bundle(
        self,
        platform_id: str,
        entities_spec: Optional[Dict[str, Any]] = None,
        schema_path: Optional[Path] = None,
    ) -> PlatformBundle:
        integration_cls = self.get_integration(platform_id)
        return integration_cls.build_bundle(
            entities_spec=entities_spec,
            schema_path=schema_path,
        )
