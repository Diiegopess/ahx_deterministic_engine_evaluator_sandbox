from __future__ import annotations

from typing import Any, Dict, List


class AuditPreviewFormatter:
    """Formatea un resumen legible en consola de la ejecución del laboratorio."""

    @staticmethod
    def format_summary(result: Dict[str, Any], max_preview: int = 15) -> str:
        source_name = result.get("source_name", "unknown")
        device = result.get("device", {}) if isinstance(result.get("device"), dict) else {}
        os_version = device.get("os_version") or result.get("os_version") or "0.0.0"
        vendor = device.get("vendor", "unknown")
        model = device.get("model", "unknown")
        scopes = [s.get("name") for s in device.get("scopes", []) if isinstance(s, dict)]
        ifaces_count = len(device.get("interfaces", []))

        report = result.get("report", {})
        summary = report.get("summary", {})
        metrics = result.get("metrics", {})
        saved = result.get("saved", {}) if isinstance(result.get("saved"), dict) else {}
        evaluations: List[Dict[str, Any]] = result.get("evaluation_results", [])

        lines: List[str] = [
            f"Archivo/Fuente : {source_name} (versión: {os_version})",
            f"Dispositivo    : {vendor} {model} | scopes={scopes} | interfaces={ifaces_count}",
            f"Score general  : {summary.get('overall_compliance_score', 0.0)}%",
            (
                f"Controles      : total={summary.get('total_controls', 0)} | "
                f"passed={summary.get('passed', 0)} | "
                f"failed={summary.get('failed', 0)} | "
                f"n/a={summary.get('not_applicable', 0)}"
            ),
            f"Tiempo total   : {metrics.get('total_elapsed_ms', 0.0)} ms",
        ]

        hardware_txt = saved.get("device_hardware_txt")
        if hardware_txt:
            lines.append(f"Hardware TXT   : {hardware_txt}")

        lines.append("-" * 60)

        for item in evaluations[:max_preview]:
            status = item.get("status", "UNKNOWN")
            rule_id = item.get("rule_id", "")
            scope = item.get("scope", "global")
            score = item.get("compliance_score", 0.0)
            title = item.get("title", "")
            lines.append(f"[{status}] {rule_id} (scope={scope}, score={score}%) - {title}")

        remaining = len(evaluations) - max_preview
        if remaining > 0:
            lines.append(f"... y {remaining} evaluaciones adicionales.")

        return "\n".join(lines)
