from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from src.infrastructure.fortinet.fortigate.fortigate_cli_formatter import format_fortigate_failed_item
from src.infrastructure.fortinet.fortigate.fortigate_conf_parser import FortiGateConfParser
from src.infrastructure.fortinet.fortigate.fortigate_scope_resolver import FortiGateScopeResolver
from src.infrastructure.fortinet.fortigate.synthetic_extractor import FortiGateSyntheticExtractor
from src.ports.config_parser import ConfigParserPort
from src.ports.entity_synthesizer import EntitySynthesizerPort
from src.ports.scope_resolver import ScopeResolverPort


FORTIGATE_DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_FORTIGATE_SCHEMA_PATH = FORTIGATE_DATA_DIR / "fortigate_entity_sections.json"



@dataclass(frozen=True)
class PlatformBundle:
    """Agrupa los adaptadores y metadatos de esquema de una plataforma/dispositivo."""

    platform_id: str
    vendor: str
    os_family: str
    schema_path: Path
    parser: ConfigParserPort
    scope_resolver: ScopeResolverPort
    cli_formatter: Callable[..., str]
    entity_synthesizer: Optional[EntitySynthesizerPort] = None


class FortiGateIntegration:
    """Fábrica y detector de integración para dispositivos FortiGate (FortiOS)."""

    platform_id = "fortigate"
    vendor = "fortinet"
    os_family = "fortios"

    @classmethod
    def default_schema_path(cls) -> Path:
        return DEFAULT_FORTIGATE_SCHEMA_PATH

    @classmethod
    def supports(cls, raw_content: str, source_name: str = "") -> bool:
        head = "\n".join(raw_content.splitlines()[:35]).lower()
        body_low = raw_content.lower()
        name_low = source_name.lower()

        if any(marker in head or marker in name_low for marker in ("fortianalyzer", "fortimanager", "fortiweb", "fortiauthenticator")):
            return False

        has_fgt_header = (
            "config-version=fgt" in head
            or "config-version=fortigate" in head
            or "fortigate" in head
            or "fortios" in head
            or "fgt" in name_low
            or "fortigate" in name_low
        )
        has_fgt_cli = (
            "config system global" in body_low
            and "end" in body_low
            and (
                "config firewall policy" in body_low
                or "config system interface" in body_low
                or "config router static" in body_low
            )
        )
        return has_fgt_header or has_fgt_cli

    @classmethod
    def build_bundle(
        cls,
        entities_spec: Optional[Dict[str, Any]] = None,
        schema_path: Optional[Path] = None,
    ) -> PlatformBundle:
        resolved_schema = Path(schema_path) if schema_path else cls.default_schema_path()
        spec = dict(entities_spec or {})
        return PlatformBundle(
            platform_id=cls.platform_id,
            vendor=cls.vendor,
            os_family=cls.os_family,
            schema_path=resolved_schema,
            parser=FortiGateConfParser(entities_spec=spec),
            scope_resolver=FortiGateScopeResolver(entities_spec=spec),
            cli_formatter=format_fortigate_failed_item,
            entity_synthesizer=FortiGateSyntheticExtractor(entities_spec=spec),
        )
