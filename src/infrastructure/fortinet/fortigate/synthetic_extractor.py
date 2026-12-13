from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from src.domain.extractor import EntityExtractor
from src.domain.models import DeviceContext

SyntheticHandlerFn = Callable[
    ["FortiGateSyntheticExtractor", str, Dict[str, Any], Dict[str, Any], DeviceContext, str],
    Dict[str, Dict[str, List[Dict[str, Any]]]],
]


class FortiGateSyntheticExtractor:
    """Forjador de entidades virtuales/derivadas para FortiGate por ámbito."""

    def __init__(self, entities_spec: Optional[Dict[str, Any]] = None) -> None:
        self.entities_spec: Dict[str, Any] = dict(entities_spec or {})
        self._base_extractor = EntityExtractor(entities_spec=self.entities_spec)
        self._handlers: Dict[str, SyntheticHandlerFn] = {
            "wan_interface": self._synthesize_wan_interface,
            "system_status": self._synthesize_system_status,
        }

    def register_handler(self, handler_name: str, handler: SyntheticHandlerFn) -> None:
        name = str(handler_name or "").strip()
        if name:
            self._handlers[name] = handler

    def synthesize_by_scope(
        self,
        extracted_by_scope: Dict[str, Dict[str, List[Dict[str, Any]]]],
        parsed_ast: Dict[str, Any],
        device: DeviceContext,
    ) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
        os_version = device.os_version or str(parsed_ast.get("metadata", {}).get("version", "7.4.0"))
        synthesized: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
            scope_name: dict(entities) for scope_name, entities in extracted_by_scope.items()
        }
        synthesized.setdefault("global", {})

        for scope in device.scopes:
            synthesized.setdefault(scope.name, {})

        for entity_key, spec in self.entities_spec.items():
            if not isinstance(spec, dict):
                continue
            synthetic = str(spec.get("synthetic_handler") or "").strip()
            if not synthetic:
                continue

            handler = self._handlers.get(synthetic)
            if handler is not None:
                synthesized = handler(self, entity_key, spec, parsed_ast, device, os_version) or synthesized

        return synthesized

    def _synthesize_wan_interface(
        self,
        entity_key: str,
        spec: Dict[str, Any],
        parsed_ast: Dict[str, Any],
        device: DeviceContext,
        os_version: str,
    ) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
        topology = device.metadata.get("topology", {}) if isinstance(device.metadata, dict) else {}
        wan_map = (
            topology.get("wan_interfaces_by_scope")
            or topology.get("wan_interfaces_by_vdom")
            or {}
        )
        result: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        for scope_name, ifaces in wan_map.items():
            scope_ctx = device.get_scope(scope_name)
            result.setdefault(scope_name, {})[entity_key] = [
                self._base_extractor.normalize_record(iface, spec, os_version, scope_ctx)
                for iface in ifaces
            ]
        return result

    def _synthesize_system_status(
        self,
        entity_key: str,
        spec: Dict[str, Any],
        parsed_ast: Dict[str, Any],
        device: DeviceContext,
        os_version: str,
    ) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
        meta = parsed_ast.get("metadata", {}) if isinstance(parsed_ast.get("metadata"), dict) else {}
        global_sec = (
            parsed_ast.get("global", {}).get("system global", {})
            if isinstance(parsed_ast.get("global"), dict)
            else {}
        )
        record: Dict[str, Any] = {
            "version": os_version,
            "model": device.model or meta.get("model", "FortiGate"),
            "build": meta.get("build", ""),
            "serial": device.serial or meta.get("serial", ""),
            "hostname": device.hostname
            or (global_sec.get("hostname", "") if isinstance(global_sec, dict) else ""),
        }
        global_ctx = device.get_scope("global")
        return {
            "global": {
                entity_key: [
                    self._base_extractor.normalize_record(record, spec, os_version, global_ctx)
                ]
            }
        }

    def enrich_extracted_by_scope(
        self,
        extracted_by_scope: Dict[str, Dict[str, List[Dict[str, Any]]]],
        parsed_ast: Dict[str, Any],
        device: DeviceContext,
    ) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
        merged: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
            scope_name: dict(entities) for scope_name, entities in extracted_by_scope.items()
        }
        synthesized = self.synthesize_by_scope(
            extracted_by_scope=merged,
            parsed_ast=parsed_ast,
            device=device,
        )
        for scope_name, entities in synthesized.items():
            merged.setdefault(scope_name, {}).update(entities)
        return merged
