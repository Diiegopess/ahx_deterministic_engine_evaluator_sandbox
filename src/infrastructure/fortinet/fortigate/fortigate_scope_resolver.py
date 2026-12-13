from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional

from src.domain.models import DeviceContext, NetworkInterface, ScopeContext
from src.infrastructure.fortinet.fortigate.profiles.fortigate_model_profile import FortiGateModelProfile
from src.ports.scope_resolver import ScopeResolverPort

_LAG_NAME_RE = re.compile(r"^(?:lag|agg|lacp|bundle|port-channel|po\d+)(?:[-_.\d]|$)", re.IGNORECASE)


class FortiGateScopeResolver(ScopeResolverPort):
    """Construye DeviceContext, scopes (global + VDOMs) y topología de red para FortiGate."""

    def __init__(self, entities_spec: Optional[Dict[str, Any]] = None) -> None:
        self.entities_spec: Dict[str, Any] = dict(entities_spec or {})

    def resolve_device_context(
        self,
        parsed_ast: Dict[str, Any],
        source_name: str = "",
    ) -> DeviceContext:
        meta = parsed_ast.get("metadata", {}) if isinstance(parsed_ast.get("metadata"), dict) else {}
        profile = FortiGateModelProfile.from_metadata(meta)
        global_tree = parsed_ast.get("global", {}) if isinstance(parsed_ast.get("global"), dict) else {}
        raw_vdoms = (
            parsed_ast.get("vdoms", {})
            if profile.supports_vdoms and isinstance(parsed_ast.get("vdoms"), dict)
            else {}
        )

        sys_global = self._find_single_section(global_tree, "system global")
        hostname = str(
            sys_global.get("hostname")
            or meta.get("hostname")
            or source_name
            or "fortigate"
        )
        model = str(meta.get("model") or profile.display_name or "FortiGate")
        serial = sys_global.get("alias") or meta.get("serial")
        os_version = str(meta.get("version") or "0.0.0")
        device_id = str(serial or hostname).strip() or "fortigate-device"

        vdom_names = [str(name).strip() for name in raw_vdoms.keys() if str(name).strip()]
        is_segmented = profile.supports_vdoms and len(vdom_names) > 0

        interfaces, wan_by_scope = self._build_interfaces(
            device_id=device_id,
            global_tree=global_tree,
            raw_vdoms=raw_vdoms,
            vdom_names=vdom_names,
            profile=profile,
        )

        zones_by_scope = self._collect_zones_by_scope(global_tree, raw_vdoms, vdom_names)
        sdwan_by_scope = (
            self._collect_sdwan_by_scope(global_tree, raw_vdoms, vdom_names)
            if profile.supports_sdwan
            else {"global": {"enabled": False, "zones": [], "members": []}}
        )

        scopes: List[ScopeContext] = [
            ScopeContext(
                scope_id=f"{device_id}:global",
                name="global",
                kind="global",
                device_id=device_id,
                is_default=not is_segmented,
                config_tree=global_tree,
                interface_ids=[
                    iface.interface_id
                    for iface in interfaces
                    if (iface.scope_name or "global") == "global"
                ],
                metadata={
                    "wan_interfaces": wan_by_scope.get("global", []),
                    "zones": zones_by_scope.get("global", []),
                    "sdwan": sdwan_by_scope.get("global", {"enabled": False, "zones": [], "members": []}),
                },
            )
        ]

        for idx, vdom_name in enumerate(vdom_names):
            vdom_tree = raw_vdoms.get(vdom_name) if isinstance(raw_vdoms.get(vdom_name), dict) else {}
            scopes.append(
                ScopeContext(
                    scope_id=f"{device_id}:scope:{vdom_name}",
                    name=vdom_name,
                    kind="scope",
                    device_id=device_id,
                    is_default=(idx == 0),
                    config_tree=vdom_tree,
                    interface_ids=[
                        iface.interface_id
                        for iface in interfaces
                        if iface.scope_name == vdom_name
                    ],
                    metadata={
                        "scope_origin": "vdom",
                        "wan_interfaces": wan_by_scope.get(vdom_name, []),
                        "zones": zones_by_scope.get(vdom_name, []),
                        "sdwan": sdwan_by_scope.get(vdom_name, {"enabled": False, "zones": [], "members": []}),
                    },
                )
            )

        topology_summary = {
            "multi_scope_enabled": is_segmented,
            "scopes_detected": [s.name for s in scopes],
            "wan_interfaces_by_scope": wan_by_scope,
            "zones_by_scope": zones_by_scope,
            "sdwan_by_scope": sdwan_by_scope,
        }

        return DeviceContext(
            device_id=device_id,
            vendor="fortinet",
            model=model,
            serial=str(serial) if serial else None,
            os_family="fortios",
            os_version=os_version,
            hostname=hostname,
            is_partitioned=is_segmented,
            scopes=scopes,
            interfaces=interfaces,
            metadata={
                "source_name": source_name,
                "model_profile": profile.to_dict(),
                "topology": topology_summary,
            },
        )

    def _build_interfaces(
        self,
        device_id: str,
        global_tree: Dict[str, Any],
        raw_vdoms: Dict[str, Any],
        vdom_names: List[str],
        profile: FortiGateModelProfile,
    ) -> tuple[List[NetworkInterface], Dict[str, List[Dict[str, Any]]]]:
        interfaces: List[NetworkInterface] = []
        wan_by_scope: Dict[str, List[Dict[str, Any]]] = {"global": []}
        for vdom_name in vdom_names:
            wan_by_scope.setdefault(vdom_name, [])

        raw_ifaces_list = self._collect_raw_interfaces(global_tree, raw_vdoms)
        default_scope = vdom_names[0] if vdom_names else "global"

        for iface_name, attrs, origin_scope in raw_ifaces_list:
            vdom_val = str(attrs.get("vdom") or "").strip() if profile.supports_vdoms else ""
            if vdom_val:
                scope_name = vdom_val
            elif origin_scope != "global" and profile.supports_vdoms:
                scope_name = origin_scope
            else:
                scope_name = default_scope

            wan_by_scope.setdefault(scope_name, [])

            dedicated_to = str(attrs.get("dedicated-to") or "").strip().lower() or None
            kind = self._infer_kind(iface_name=iface_name, attrs=attrs, profile=profile)
            role = self._infer_role(iface_name=iface_name, attrs=attrs, dedicated_to=dedicated_to)
            media_type = self._infer_media_type(kind=kind, attrs=attrs)
            admin_status = self._normalize_admin_status(attrs.get("status"))
            ip_list = self._extract_ips(attrs.get("ip"))
            mgmt_services = self._extract_services(attrs.get("allowaccess"))
            alias = str(attrs.get("alias") or attrs.get("description") or "").strip() or None

            rec_payload = copy.deepcopy(attrs)
            rec_payload["name"] = iface_name
            rec_payload["scope"] = scope_name
            rec_payload["role"] = role
            rec_payload["kind"] = kind
            rec_payload["admin_status"] = admin_status
            if dedicated_to:
                rec_payload["dedicated_to"] = dedicated_to

            iface = NetworkInterface(
                interface_id=f"{device_id}:{iface_name}",
                device_id=device_id,
                vendor="fortinet",
                native_name=iface_name,
                alias=alias,
                kind=kind,
                media_type=media_type,
                role=role,
                scope_name=scope_name,
                admin_status=admin_status,
                ip_addresses=ip_list,
                allowed_mgmt_services=mgmt_services,
                raw_attributes=rec_payload,
            )
            interfaces.append(iface)

            if role == "wan":
                wan_by_scope[scope_name].append(rec_payload)

        return interfaces, wan_by_scope

    @classmethod
    def _collect_zones_by_scope(
        cls,
        global_tree: Dict[str, Any],
        raw_vdoms: Dict[str, Any],
        vdom_names: List[str],
    ) -> Dict[str, List[Dict[str, Any]]]:
        zones_map: Dict[str, List[Dict[str, Any]]] = {"global": []}
        for vdom_name in vdom_names:
            zones_map.setdefault(vdom_name, [])

        default_scope = vdom_names[0] if vdom_names else "global"

        for zone_name, attrs in cls._collect_entries_from_tree(global_tree, "system zone"):
            target_scope = str(attrs.get("vdom") or default_scope).strip() or default_scope
            zones_map.setdefault(target_scope, []).append(
                {
                    "name": zone_name,
                    "scope": target_scope,
                    "interfaces": cls._extract_tokens(attrs.get("interface")),
                    "intrazone": str(attrs.get("intrazone") or "").strip().lower() or None,
                    "description": str(attrs.get("description") or "").strip() or None,
                }
            )

        for vdom_name, vdom_tree in raw_vdoms.items():
            if not isinstance(vdom_tree, dict):
                continue
            for zone_name, attrs in cls._collect_entries_from_tree(vdom_tree, "system zone"):
                zones_map.setdefault(vdom_name, []).append(
                    {
                        "name": zone_name,
                        "scope": vdom_name,
                        "interfaces": cls._extract_tokens(attrs.get("interface")),
                        "intrazone": str(attrs.get("intrazone") or "").strip().lower() or None,
                        "description": str(attrs.get("description") or "").strip() or None,
                    }
                )

        return zones_map

    @classmethod
    def _collect_sdwan_by_scope(
        cls,
        global_tree: Dict[str, Any],
        raw_vdoms: Dict[str, Any],
        vdom_names: List[str],
    ) -> Dict[str, Dict[str, Any]]:
        sdwan_map: Dict[str, Dict[str, Any]] = {
            "global": {"enabled": False, "zones": [], "members": []},
        }
        for vdom_name in vdom_names:
            sdwan_map[vdom_name] = {"enabled": False, "zones": [], "members": []}

        default_scope = vdom_names[0] if vdom_names else "global"

        g_sdwan = cls._parse_sdwan_section(global_tree, default_scope)
        if g_sdwan["enabled"]:
            sdwan_map[default_scope] = g_sdwan

        for vdom_name, vdom_tree in raw_vdoms.items():
            if not isinstance(vdom_tree, dict):
                continue
            v_sdwan = cls._parse_sdwan_section(vdom_tree, vdom_name)
            if v_sdwan["enabled"]:
                sdwan_map[vdom_name] = v_sdwan

        return sdwan_map

    @classmethod
    def _parse_sdwan_section(cls, tree: Dict[str, Any], scope_name: str) -> Dict[str, Any]:
        sec = cls._find_single_section(tree, "system sdwan")
        if not sec:
            sec = cls._find_single_section(tree, "system virtual-wan-link")
        if not isinstance(sec, dict) or not sec:
            return {"enabled": False, "scope": scope_name, "zones": [], "members": []}

        status = str(sec.get("status") or "enable").strip().lower()
        zones: List[Dict[str, Any]] = []
        zone_sec = sec.get("zone")
        if isinstance(zone_sec, dict) and isinstance(zone_sec.get("__entries__"), dict):
            for z_name, z_attrs in zone_sec["__entries__"].items():
                if isinstance(z_attrs, dict):
                    zones.append(
                        {
                            "name": str(z_name),
                            "service_sla_tie_break": z_attrs.get("service-sla-tie-break"),
                        }
                    )

        members: List[Dict[str, Any]] = []
        mem_sec = sec.get("members")
        if isinstance(mem_sec, dict) and isinstance(mem_sec.get("__entries__"), dict):
            for m_id, m_attrs in mem_sec["__entries__"].items():
                if isinstance(m_attrs, dict):
                    members.append(
                        {
                            "seq_num": str(m_id),
                            "interface": str(m_attrs.get("interface") or "").strip(),
                            "zone": str(m_attrs.get("zone") or "").strip() or None,
                            "gateway": str(m_attrs.get("gateway") or "").strip() or None,
                            "status": cls._normalize_admin_status(m_attrs.get("status")),
                        }
                    )

        is_enabled = status != "disable" and (len(zones) > 0 or len(members) > 0 or "status" in sec)
        return {
            "enabled": is_enabled,
            "scope": scope_name,
            "status": status,
            "zones": zones,
            "members": members,
        }

    @classmethod
    def _find_single_section(cls, tree: Dict[str, Any], section_name: str) -> Dict[str, Any]:
        if not isinstance(tree, dict):
            return {}
        direct = tree.get(section_name)
        if isinstance(direct, dict):
            return direct
        for key, val in tree.items():
            if key == "__entries__" or not isinstance(val, dict):
                continue
            found = cls._find_single_section(val, section_name)
            if found:
                return found
        return {}

    @classmethod
    def _collect_entries_from_tree(cls, tree: Any, section_name: str) -> List[tuple[str, Dict[str, Any]]]:
        results: List[tuple[str, Dict[str, Any]]] = []
        if not isinstance(tree, dict):
            return results

        sec = tree.get(section_name)
        if isinstance(sec, dict) and isinstance(sec.get("__entries__"), dict):
            for k, v in sec["__entries__"].items():
                if isinstance(v, dict):
                    results.append((str(k), dict(v)))

        for key, val in tree.items():
            if key in {"__entries__", section_name} or not isinstance(val, dict):
                continue
            results.extend(cls._collect_entries_from_tree(val, section_name))

        return results

    @classmethod
    def _collect_raw_interfaces(
        cls,
        global_tree: Dict[str, Any],
        raw_vdoms: Dict[str, Any],
    ) -> List[tuple[str, Dict[str, Any], str]]:
        collected: List[tuple[str, Dict[str, Any], str]] = []
        seen_names: set[str] = set()

        for name, attrs in cls._collect_entries_from_tree(global_tree, "system interface"):
            if name not in seen_names:
                seen_names.add(name)
                collected.append((name, attrs, "global"))

        for vdom_name, vdom_tree in raw_vdoms.items():
            if not isinstance(vdom_tree, dict):
                continue
            for name, attrs in cls._collect_entries_from_tree(vdom_tree, "system interface"):
                if name not in seen_names:
                    seen_names.add(name)
                    collected.append((name, attrs, str(vdom_name)))

        return collected

    @staticmethod
    def _infer_kind(
        iface_name: str,
        attrs: Dict[str, Any],
        profile: Optional[FortiGateModelProfile] = None,
    ) -> str:
        low_name = iface_name.lower()
        iface_type = str(attrs.get("type") or "").strip().lower()
        internal_prefixes = tuple(p.lower() for p in (profile.internal_vlink_prefixes if profile else ("npu",)))

        if iface_type in ("vlan", "8021q") or attrs.get("vlanid") is not None:
            return "vlan"
        if iface_type in ("aggregate", "lacp", "redundant"):
            return "lag"
        if not iface_type and _LAG_NAME_RE.match(low_name):
            return "lag"
        if iface_type in ("loopback",) or "loopback" in low_name:
            return "loopback"
        if iface_type in ("tunnel", "ipsec", "gre", "ssl.root") or low_name.startswith(("ipsec", "gre", "ssl.")):
            return "tunnel"
        if iface_type in ("vdom-link", "emac-vlan", "vxlan", "geneve", "software-switch", "vap-switch"):
            return "virtual"
        if "vlink" in low_name or (internal_prefixes and low_name.startswith(internal_prefixes)):
            return "virtual"
        return "physical"

    @staticmethod
    def _infer_role(
        iface_name: str,
        attrs: Dict[str, Any],
        dedicated_to: Optional[str] = None,
    ) -> str:
        if dedicated_to in ("management", "mgmt"):
            return "mgmt"

        explicit_role = str(attrs.get("role") or "").strip().lower()
        if explicit_role in ("wan", "lan", "dmz"):
            return explicit_role

        low_name = iface_name.lower()
        if "mgmt" in low_name or "management" in low_name:
            return "mgmt"
        if low_name.startswith("wan"):
            return "wan"
        if "dmz" in low_name:
            return "dmz"
        return "undefined"

    @staticmethod
    def _infer_media_type(kind: str, attrs: Dict[str, Any]) -> Optional[str]:
        if kind in ("vlan", "lag", "loopback", "tunnel", "virtual"):
            return "virtual"
        med = str(attrs.get("mediatype") or "").strip().lower()
        if "sfp" in med or "fiber" in med or "optical" in med:
            return "fiber"
        if med:
            return "copper"
        return None

    @staticmethod
    def _normalize_admin_status(raw_status: Any) -> str:
        val = str(raw_status or "up").strip().lower()
        if val in ("down", "disable", "disabled", "admin-down"):
            return "down"
        return "up"

    @staticmethod
    def _extract_ips(raw_ip: Any) -> List[str]:
        if isinstance(raw_ip, list):
            return [str(x).strip() for x in raw_ip if str(x).strip()]
        if isinstance(raw_ip, str) and raw_ip.strip():
            return [raw_ip.strip()]
        return []

    @staticmethod
    def _extract_tokens(raw_val: Any) -> List[str]:
        if isinstance(raw_val, list):
            return [str(s).strip() for s in raw_val if str(s).strip()]
        if isinstance(raw_val, str) and raw_val.strip():
            return [tok.strip() for tok in raw_val.split() if tok.strip()]
        return []

    @staticmethod
    def _extract_services(raw_services: Any) -> List[str]:
        if isinstance(raw_services, list):
            return [str(s).strip().lower() for s in raw_services if str(s).strip()]
        if isinstance(raw_services, str) and raw_services.strip():
            return [tok.strip().lower() for tok in raw_services.split() if tok.strip()]
        return []
