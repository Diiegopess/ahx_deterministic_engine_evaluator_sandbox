from __future__ import annotations

from src.infrastructure.fortinet.fortigate.fortigate_cli_formatter import format_fortigate_failed_item
from src.infrastructure.fortinet.fortigate.fortigate_conf_parser import FortiGateConfParser
from src.infrastructure.fortinet.fortigate.fortigate_integration import (
    DEFAULT_FORTIGATE_SCHEMA_PATH,
    FORTIGATE_DATA_DIR,
    FortiGateIntegration,
    PlatformBundle,
)
from src.infrastructure.fortinet.fortigate.fortigate_scope_resolver import FortiGateScopeResolver
from src.infrastructure.fortinet.fortigate.profiles.fortigate_model_profile import FortiGateModelProfile
from src.infrastructure.fortinet.fortigate.synthetic_extractor import FortiGateSyntheticExtractor

__all__ = [
    "DEFAULT_FORTIGATE_SCHEMA_PATH",
    "FORTIGATE_DATA_DIR",
    "FortiGateConfParser",
    "FortiGateIntegration",
    "FortiGateModelProfile",
    "FortiGateScopeResolver",
    "FortiGateSyntheticExtractor",
    "PlatformBundle",
    "format_fortigate_failed_item",
]
