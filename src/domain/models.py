from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class NetworkInterface:
    """Representación agnóstica de una interfaz física o lógica del dispositivo."""

    interface_id: str
    device_id: str
    vendor: str
    native_name: str
    alias: Optional[str] = None
    kind: str = "physical"  # "physical" | "vlan" | "lag" | "loopback" | "tunnel" | "virtual"
    media_type: Optional[str] = None  # "copper" | "fiber" | "sfp" | "virtual" | None
    role: str = "undefined"  # "mgmt" | "wan" | "lan" | "dmz" | "ha" | "undefined"
    scope_name: Optional[str] = None  # Ámbito al que pertenece (ej. "global", "root", "Gestion")
    admin_status: str = "up"  # "up" | "down"
    ip_addresses: List[str] = field(default_factory=list)
    allowed_mgmt_services: List[str] = field(default_factory=list)
    speed_mbps: Optional[int] = None
    mac_address: Optional[str] = None
    raw_attributes: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScopeContext:
    """Ámbito lógico de configuración asociado a un dispositivo (global o particionado)."""

    scope_id: str
    name: str
    kind: str = "global"  # "global" | "scope"
    device_id: str = ""
    is_default: bool = False
    config_tree: Dict[str, Any] = field(default_factory=dict)
    interface_ids: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scope_id": self.scope_id,
            "name": self.name,
            "kind": self.kind,
            "device_id": self.device_id,
            "is_default": self.is_default,
            "interface_ids": list(self.interface_ids),
            "metadata": dict(self.metadata),
        }


@dataclass
class DeviceContext:
    """Contexto agnóstico de dispositivo que agrupa ámbitos e inventario de interfaces."""

    device_id: str
    vendor: str
    model: str = "unknown"
    serial: Optional[str] = None
    os_family: str = "unknown"
    os_version: str = "0.0.0"
    hostname: str = ""
    is_partitioned: bool = False
    scopes: List[ScopeContext] = field(default_factory=list)
    interfaces: List[NetworkInterface] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def get_scope(self, name: str) -> Optional[ScopeContext]:
        for sc in self.scopes:
            if sc.name == name or sc.scope_id == name:
                return sc
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "device_id": self.device_id,
            "vendor": self.vendor,
            "model": self.model,
            "serial": self.serial,
            "os_family": self.os_family,
            "os_version": self.os_version,
            "hostname": self.hostname,
            "is_partitioned": self.is_partitioned,
            "scopes": [s.to_dict() for s in self.scopes],
            "interfaces": [i.to_dict() for i in self.interfaces],
            "metadata": dict(self.metadata),
        }


@dataclass
class CheckResult:
    """Resultado individual de una verificación sobre un campo o condición."""

    field: str
    operator: str
    expected: Any
    observed: Any
    passed: bool
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ItemEvaluation:
    """Resultado de evaluar una instancia o registro concreto de una entidad."""

    item_id: str
    matched_where: bool
    passed: bool
    checks: List[CheckResult] = field(default_factory=list)
    raw_excerpt: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "item_id": self.item_id,
            "matched_where": self.matched_where,
            "passed": self.passed,
            "checks": [c.to_dict() for c in self.checks],
            "raw_excerpt": self.raw_excerpt,
        }


@dataclass
class DeterministicRuleResult:
    """Resultado completo de evaluar una regla determinista en un ámbito."""

    rule_id: str
    title: str
    entity: str
    scope: str
    status: str  # "PASSED" | "FAILED" | "NOT_APPLICABLE"
    quantifier: str
    requirement: str
    total_items_in_scope: int
    evaluated_items_count: int
    passed_items_count: int
    failed_items_count: int
    compliance_score: float
    failed_item_ids: List[str] = field(default_factory=list)
    failed_items_details: List[ItemEvaluation] = field(default_factory=list)
    passed_items_sample: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    eval_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "title": self.title,
            "entity": self.entity,
            "scope": self.scope,
            "status": self.status,
            "quantifier": self.quantifier,
            "requirement": self.requirement,
            "total_items_in_scope": self.total_items_in_scope,
            "evaluated_items_count": self.evaluated_items_count,
            "passed_items_count": self.passed_items_count,
            "failed_items_count": self.failed_items_count,
            "compliance_score": round(self.compliance_score, 2),
            "failed_item_ids": list(self.failed_item_ids),
            "failed_items_details": [i.to_dict() for i in self.failed_items_details],
            "passed_items_sample": list(self.passed_items_sample),
            "notes": list(self.notes),
            "eval_ms": round(self.eval_ms, 4),
        }
