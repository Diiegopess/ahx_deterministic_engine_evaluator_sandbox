from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional

from src.domain.models import DeviceContext, ScopeContext


def _parse_version_tuple(version_str: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(version_str or "0"))]
    return tuple(nums) if nums else (0,)


def _version_matches(fw_version: str, condition_expr: str) -> bool:
    expr = str(condition_expr or "").strip()
    if not expr or expr == "*":
        return True
    m = re.match(r"^(>=|<=|==|!=|>|<)\s*(.+)$", expr)
    if not m:
        return fw_version.startswith(expr)
    op, target_str = m.group(1), m.group(2).strip()
    v_cur = _parse_version_tuple(fw_version)
    v_tgt = _parse_version_tuple(target_str)
    max_len = max(len(v_cur), len(v_tgt))
    v_cur = v_cur + (0,) * (max_len - len(v_cur))
    v_tgt = v_tgt + (0,) * (max_len - len(v_tgt))

    if op == ">=":
        return v_cur >= v_tgt
    if op == "<=":
        return v_cur <= v_tgt
    if op == "==":
        return v_cur == v_tgt
    if op == "!=":
        return v_cur != v_tgt
    if op == ">":
        return v_cur > v_tgt
    if op == "<":
        return v_cur < v_tgt
    return True


class EntityExtractor:
    """Extrae y normaliza registros declarativos por ámbito de forma agnóstica."""

    def __init__(self, entities_spec: Dict[str, Any]) -> None:
        raw_spec = dict(entities_spec or {})
        if isinstance(raw_spec.get("entities"), dict):
            raw_spec = dict(raw_spec["entities"])
        self.entities_spec: Dict[str, Any] = raw_spec

    def extract_all_by_scope(
        self,
        device: DeviceContext,
    ) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
        os_version = device.os_version or "0.0.0"
        extracted: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}

        for scope in device.scopes:
            extracted[scope.name] = self.extract_from_scope(
                scope=scope,
                os_version=os_version,
            )

        self._attach_interfaces_entity(extracted, device)
        return extracted

    def extract_from_scope(
        self,
        scope: ScopeContext,
        os_version: str = "0.0.0",
    ) -> Dict[str, List[Dict[str, Any]]]:
        result: Dict[str, List[Dict[str, Any]]] = {}
        tree = scope.config_tree or {}

        for entity_key, spec in self.entities_spec.items():
            if not isinstance(spec, dict):
                continue
            if spec.get("synthetic_handler"):
                continue

            records = self._extract_single_entity(
                tree=tree,
                spec=spec,
                os_version=os_version,
                scope=scope,
            )
            result[entity_key] = records

        return result

    def _attach_interfaces_entity(
        self,
        extracted: Dict[str, Dict[str, List[Dict[str, Any]]]],
        device: DeviceContext,
    ) -> None:
        if not device.interfaces:
            return

        by_scope: Dict[str, List[Dict[str, Any]]] = {}
        for iface in device.interfaces:
            scope_key = iface.scope_name or "global"
            by_scope.setdefault(scope_key, []).append(iface.to_dict())

        for scope_name, scope_map in extracted.items():
            scope_map.setdefault("network_interfaces", by_scope.get(scope_name, []))

    def _extract_single_entity(
        self,
        tree: Dict[str, Any],
        spec: Dict[str, Any],
        os_version: str,
        scope: ScopeContext,
    ) -> List[Dict[str, Any]]:
        entity_type = str(spec.get("entity_type", "collection")).strip().lower()
        cli_commands: List[str] = [
            str(c).strip() for c in spec.get("cli_commands", []) if str(c).strip()
        ]
        section_names = [self._strip_config_prefix(cmd) for cmd in cli_commands]

        target_section: Optional[Dict[str, Any]] = None
        for sec_name in section_names:
            candidate = self._lookup_section(tree, sec_name)
            if isinstance(candidate, dict):
                target_section = candidate
                break

        if not isinstance(target_section, dict):
            return []

        if entity_type == "single_record":
            raw_rec = {k: v for k, v in target_section.items() if k != "__entries__"}
            normalized = self.normalize_record(raw_rec, spec, os_version, scope)
            return [normalized]

        entries_map = target_section.get("__entries__")
        if not isinstance(entries_map, dict):
            return []

        records: List[Dict[str, Any]] = []
        for entry_key, entry_val in entries_map.items():
            if not isinstance(entry_val, dict):
                continue
            raw_rec = dict(entry_val)
            raw_rec.setdefault("_id", entry_key)
            raw_rec.setdefault("name", entry_key)
            records.append(self.normalize_record(raw_rec, spec, os_version, scope))
        return records

    def normalize_record(
        self,
        raw_rec: Dict[str, Any],
        spec: Dict[str, Any],
        os_version: str,
        scope: Optional[ScopeContext] = None,
    ) -> Dict[str, Any]:
        rec = copy.deepcopy(raw_rec)

        field_aliases = spec.get("field_aliases")
        if isinstance(field_aliases, dict):
            for canonical_field, aliases in field_aliases.items():
                if canonical_field in rec and rec[canonical_field] is not None:
                    continue
                if isinstance(aliases, list):
                    for alias in aliases:
                        if alias in rec and rec[alias] is not None:
                            rec[canonical_field] = rec[alias]
                            break

        id_alias = spec.get("id_alias")
        if isinstance(id_alias, str) and id_alias.strip():
            id_val = rec.get(id_alias) or rec.get("_id") or rec.get("name")
            if id_val is not None:
                rec.setdefault(id_alias, id_val)
                rec.setdefault("_id", str(id_val))

        defaults_spec = spec.get("defaults")
        if isinstance(defaults_spec, list):
            for entry in defaults_spec:
                if not isinstance(entry, dict):
                    continue
                vc = str(entry.get("version_constraint") or "*").strip()
                vals = entry.get("values")
                if isinstance(vals, dict) and _version_matches(os_version, vc):
                    for k, v in vals.items():
                        if k not in rec or rec[k] is None:
                            rec[k] = copy.deepcopy(v)
        elif isinstance(defaults_spec, dict):
            for field_name, def_cfg in defaults_spec.items():
                if field_name in rec and rec[field_name] is not None:
                    continue
                default_val = self._resolve_default_value(def_cfg, os_version)
                if default_val is not None:
                    rec[field_name] = default_val

        if scope is not None:
            rec.setdefault("__scope__", scope.name)
            rec.setdefault("__scope_kind__", scope.kind)

        return rec

    @staticmethod
    def _resolve_default_value(def_cfg: Any, os_version: str) -> Any:
        if not isinstance(def_cfg, dict):
            return copy.deepcopy(def_cfg)

        by_version = def_cfg.get("by_version")
        if isinstance(by_version, list):
            for rule_item in by_version:
                if not isinstance(rule_item, dict):
                    continue
                cond = str(rule_item.get("when") or rule_item.get("version") or "").strip()
                if _version_matches(os_version, cond):
                    return copy.deepcopy(rule_item.get("value"))

        if "default" in def_cfg:
            return copy.deepcopy(def_cfg["default"])
        if "value" in def_cfg:
            return copy.deepcopy(def_cfg["value"])
        return None

    @staticmethod
    def _strip_config_prefix(cmd: str) -> str:
        low = cmd.lower()
        if low.startswith("config "):
            return cmd[7:].strip()
        return cmd.strip()

    @classmethod
    def _lookup_section(cls, tree: Any, section_path: str) -> Optional[Dict[str, Any]]:
        if not isinstance(tree, dict) or not section_path:
            return None

        if section_path in tree and isinstance(tree[section_path], dict):
            return tree[section_path]

        parts = [p.strip() for p in section_path.split("/") if p.strip()]
        if len(parts) > 1:
            cur: Any = tree
            matched = True
            for part in parts:
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    matched = False
                    break
            if matched and isinstance(cur, dict):
                return cur

        for key, val in tree.items():
            if not isinstance(val, dict):
                continue
            found = cls._lookup_section(val, section_path)
            if isinstance(found, dict):
                return found

        return None
