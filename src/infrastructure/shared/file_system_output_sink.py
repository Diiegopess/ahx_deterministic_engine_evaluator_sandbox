from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from src.domain.models import DeviceContext


class FilesystemOutputSink:
    """Guarda en disco los artefactos de auditoría generados durante una ejecución."""

    def __init__(self, output_dir: Path) -> None:
        self.output_dir = Path(output_dir)

    def save_audit_outputs(
        self,
        source_name: str,
        device: DeviceContext,
        parsed_ast: Dict[str, Any],
        extracted_by_scope: Dict[str, Dict[str, List[Dict[str, Any]]]],
        evaluation_results: List[Dict[str, Any]],
        template_responses: List[Dict[str, Any]],
        report_payload: Dict[str, Any],
        metrics_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        self.output_dir.mkdir(parents=True, exist_ok=True)

        ast_path = self.output_dir / "last_ast.json"
        eval_path = self.output_dir / "last_deterministic_eval.json"
        tpl_json_path = self.output_dir / "last_template_responses.json"
        tpl_txt_path = self.output_dir / "last_template_responses.txt"
        report_path = self.output_dir / "last_audit_report.json"
        hardware_txt_path = self.output_dir / "last_device_hardware.txt"

        ast_payload = {
            "source_name": source_name,
            "device": device.to_dict(),
            "parsed_ast": parsed_ast,
            "extracted_by_scope": extracted_by_scope,
        }

        ast_path.write_text(
            json.dumps(ast_payload, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        eval_path.write_text(
            json.dumps(
                {
                    "source_name": source_name,
                    "device_id": device.device_id,
                    "results": evaluation_results,
                    "metrics": metrics_payload,
                },
                indent=2,
                ensure_ascii=False,
                default=str,
            ),
            encoding="utf-8",
        )
        tpl_json_path.write_text(
            json.dumps(template_responses, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        report_path.write_text(
            json.dumps(
                {
                    **report_payload,
                    "metrics": metrics_payload,
                },
                indent=2,
                ensure_ascii=False,
                default=str,
            ),
            encoding="utf-8",
        )

        lines: List[str] = []
        for item in template_responses:
            rule_id = item.get("rule_id", "")
            bucket = item.get("template_bucket", "")
            finding = item.get("finding_translation", "")
            evidence = item.get("evidence_summary", "")
            lines.append(f"[{rule_id}] ({bucket})")
            lines.append(f"Hallazgo : {finding}")
            lines.append(f"Evidencia: {evidence}")
            lines.append("-" * 60)

        tpl_txt_path.write_text("\n".join(lines), encoding="utf-8")
        hardware_txt_path.write_text(
            self._build_hardware_report(source_name=source_name, device=device),
            encoding="utf-8",
        )

        return {
            "ast_json": str(ast_path),
            "deterministic_eval_json": str(eval_path),
            "template_responses_json": str(tpl_json_path),
            "template_responses_txt": str(tpl_txt_path),
            "audit_report_json": str(report_path),
            "device_hardware_txt": str(hardware_txt_path),
        }

    @staticmethod
    def _is_internal_npu_vlink(iface: Any) -> bool:
        name = str(getattr(iface, "native_name", "") or "").strip().lower()
        return name.startswith("npu") and "_vlink" in name

    @staticmethod
    def _get_dedicated_to(iface: Any) -> str | None:
        raw = getattr(iface, "raw_attributes", None)
        if not isinstance(raw, dict):
            return None
        val = str(raw.get("dedicated_to") or raw.get("dedicated-to") or "").strip().lower()
        return val or None

    @classmethod
    def _format_iface_line(cls, iface: Any) -> str:
        raw = iface.raw_attributes if isinstance(iface.raw_attributes, dict) else {}
        dedicated = cls._get_dedicated_to(iface)

        parts = [
            f"- {iface.native_name}",
            f"scope={iface.scope_name or 'global'}",
            f"status={iface.admin_status}",
        ]
        if iface.role and str(iface.role).lower() != "undefined":
            parts.append(f"role={iface.role}")
        if iface.ip_addresses:
            parts.append(f"ip=[{', '.join(iface.ip_addresses)}]")
        if iface.allowed_mgmt_services:
            parts.append(f"allowaccess=[{', '.join(iface.allowed_mgmt_services)}]")
        if dedicated:
            parts.append(f"dedicated_to={dedicated}")
        if raw.get("vlanid") is not None:
            parts.append(f"vlanid={raw.get('vlanid')}")
        if raw.get("interface"):
            parts.append(f"parent={raw.get('interface')}")
        if raw.get("member"):
            parts.append(f"members=[{raw.get('member')}]")
        if iface.alias:
            parts.append(f"alias={iface.alias}")
        if iface.media_type and str(iface.kind).lower() == "physical":
            parts.append(f"media={iface.media_type}")
        if iface.speed_mbps:
            parts.append(f"speed={iface.speed_mbps}Mbps")
        return " | ".join(parts)

    @classmethod
    def _build_hardware_report(cls, source_name: str, device: DeviceContext) -> str:
        physical_interfaces = [
            iface
            for iface in device.interfaces
            if str(iface.kind).lower() == "physical"
            and not cls._is_internal_npu_vlink(iface)
        ]
        dedicated_interfaces = [
            iface
            for iface in physical_interfaces
            if cls._get_dedicated_to(iface) is not None
        ]
        lag_interfaces = [
            iface for iface in device.interfaces if str(iface.kind).lower() == "lag"
        ]
        vlan_interfaces = [
            iface for iface in device.interfaces if str(iface.kind).lower() == "vlan"
        ]

        topology = device.metadata.get("topology", {}) if isinstance(device.metadata, dict) else {}
        zones_by_scope = topology.get("zones_by_scope", {}) if isinstance(topology, dict) else {}
        sdwan_by_scope = topology.get("sdwan_by_scope", {}) if isinstance(topology, dict) else {}

        all_zones: List[Dict[str, Any]] = []
        for sc_zones in zones_by_scope.values():
            if isinstance(sc_zones, list):
                all_zones.extend(sc_zones)

        active_sdwan_scopes: List[Dict[str, Any]] = [
            info
            for info in sdwan_by_scope.values()
            if isinstance(info, dict) and info.get("enabled")
        ]

        scope_names = [s.name for s in device.scopes] or ["global"]

        lines: List[str] = [
            "RESUMEN DE HARDWARE, SCOPES Y NETWORK INVENTORY",
            "=" * 60,
            f"Fuente             : {source_name}",
            f"Device ID          : {device.device_id}",
            f"Vendor / Model     : {device.vendor} / {device.model}",
            f"OS                 : {device.os_family} {device.os_version}",
            f"Hostname           : {device.hostname or 'N/D'}",
            f"Serial             : {device.serial or 'N/D'}",
            f"Multi-scope        : {'si' if device.is_partitioned else 'no'}",
            f"Scopes ({len(scope_names)})      : {', '.join(scope_names)}",
            f"Fisicas            : {len(physical_interfaces)}",
            f"Dedicadas          : {len(dedicated_interfaces)}",
            f"Aggregate / LAG    : {len(lag_interfaces)}",
            f"VLANs              : {len(vlan_interfaces)}",
            f"Zones              : {len(all_zones)}",
            f"SD-WAN scopes      : {len(active_sdwan_scopes)}",
            "",
            "SCOPES CONFIGURADOS",
            "-" * 60,
        ]

        for sc in device.scopes:
            lines.append(
                f"- {sc.name} (id={sc.scope_id}, kind={sc.kind}, default={sc.is_default}, "
                f"interfaces_asignadas={len(sc.interface_ids)})"
            )

        lines.extend(
            [
                "",
                f"INTERFACES DEDICADAS ({len(dedicated_interfaces)})",
                "-" * 60,
            ]
        )
        if not dedicated_interfaces:
            lines.append("No se detectaron interfaces dedicadas.")
        else:
            for iface in dedicated_interfaces:
                lines.append(cls._format_iface_line(iface))

        lines.extend(
            [
                "",
                f"INTERFACES FISICAS ({len(physical_interfaces)})",
                "-" * 60,
            ]
        )
        if not physical_interfaces:
            lines.append("No se detectaron interfaces fisicas.")
        else:
            for iface in physical_interfaces:
                lines.append(cls._format_iface_line(iface))

        lines.extend(
            [
                "",
                f"AGGREGATE / LAG ({len(lag_interfaces)})",
                "-" * 60,
            ]
        )
        if not lag_interfaces:
            lines.append("No configuradas.")
        else:
            for iface in lag_interfaces:
                lines.append(cls._format_iface_line(iface))

        lines.extend(
            [
                "",
                f"VLANS ({len(vlan_interfaces)})",
                "-" * 60,
            ]
        )
        if not vlan_interfaces:
            lines.append("No configuradas.")
        else:
            for iface in vlan_interfaces:
                lines.append(cls._format_iface_line(iface))

        lines.extend(
            [
                "",
                f"ZONES ({len(all_zones)})",
                "-" * 60,
            ]
        )
        if not all_zones:
            lines.append("No configuradas.")
        else:
            for z in all_zones:
                members = ", ".join(z.get("interfaces", []))
                z_parts = [f"- {z.get('name')}", f"scope={z.get('scope')}"]
                if z.get("intrazone"):
                    z_parts.append(f"intrazone={z.get('intrazone')}")
                if members:
                    z_parts.append(f"interfaces=[{members}]")
                lines.append(" | ".join(z_parts))

        lines.extend(
            [
                "",
                f"SD-WAN ({len(active_sdwan_scopes)})",
                "-" * 60,
            ]
        )
        if not active_sdwan_scopes:
            lines.append("No configurada.")
        else:
            for sd in active_sdwan_scopes:
                z_names = [z.get("name", "") for z in sd.get("zones", []) if isinstance(z, dict)]
                m_desc = [
                    f"{m.get('interface')} (zone={m.get('zone')}, status={m.get('status')})"
                    for m in sd.get("members", [])
                    if isinstance(m, dict)
                ]
                sd_parts = [f"- scope={sd.get('scope')}"]
                if sd.get("status"):
                    sd_parts.append(f"status={sd.get('status')}")
                if z_names:
                    sd_parts.append(f"zones=[{', '.join(z_names)}]")
                if m_desc:
                    sd_parts.append(f"members=[{', '.join(m_desc)}]")
                lines.append(" | ".join(sd_parts))

        return "\n".join(lines) + "\n"
