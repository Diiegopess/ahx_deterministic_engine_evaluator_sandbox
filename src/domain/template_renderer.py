### src/domain/template_renderer.py

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.domain.models import DeterministicRuleResult, ItemEvaluation


_INTERNAL_REASON_RE = re.compile(
    r"Valor configurado:\s*(True|False)\s*\(valor=['\"]?(None\vert{}null)['\"]?\)",
    re.IGNORECASE,
)


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return f"{{{key}}}"


def _clean_text(val: Any, fallback: str) -> str:
    if val is None:
        return fallback
    text = str(val).strip()
    if not text or text.lower() in ("none", "null", "false") or _INTERNAL_REASON_RE.search(text):
        return fallback
    return text


def _default_item_summary(
    item: ItemEvaluation,
    entity_type: str = "collection",
    cli_commands: Optional[List[str]] = None,
) -> str:
    excerpt = item.raw_excerpt if isinstance(item.raw_excerpt, dict) else {}
    failed_fields = [
        f"{chk.field}={chk.observed}"
        for chk in item.checks
        if not chk.passed
    ]
    detail_str = ", ".join(failed_fields) if failed_fields else str(excerpt)
    prefix = (cli_commands or [entity_type])[0]
    return f"[{prefix}] {item.item_id}: {detail_str}"


def resolve_template_bucket(det: DeterministicRuleResult) -> str:
    if det.status == "NOT_APPLICABLE":
        return "not_applicable"
    if det.status == "PASSED":
        return "passed"
    if det.passed_items_count > 0 or (0.0 < det.compliance_score < 100.0):
        return "partial"
    return "failed"


def _extract_first_failure_info(det: DeterministicRuleResult) -> Tuple[str, str, str]:
    for item in det.failed_items_details:
        for chk in item.checks:
            if not chk.passed:
                field = _clean_text(chk.field, "campo")
                observed = _clean_text(chk.observed, "No configurado")
                default_reason = (
                    f"El campo '{field}' no tiene un valor o perfil asignado"
                    if str(chk.operator) == "is_configured"
                    else f"El campo '{field}' no cumple con el criterio esperado"
                )
                reason = _clean_text(chk.reason, default_reason)
                return field, observed, reason
    return "n/a", "No configurado", "No cumple el criterio"


def _default_templates_for_bucket(
    bucket: str,
    values: Dict[str, Any],
    det: DeterministicRuleResult,
) -> Tuple[str, str]:
    score = round(det.compliance_score, 2)
    if bucket == "not_applicable":
        finding = f"Control no aplicable en '{det.scope}'."
        evidence = _clean_text(det.notes, "Sin elementos aplicables en este scope.")
        return finding, evidence

    if bucket == "passed":
        finding = (
            f"En '{det.scope}', el control cumple "
            f"({det.passed_items_count}/{det.evaluated_items_count} evaluados, {score}%)."
        )
        evidence = "Todos los elementos evaluados cumplen el criterio establecido."
        return finding, evidence

    if bucket == "partial":
        finding = (
            f"En '{det.scope}', cumplimiento parcial: "
            f"{det.passed_items_count}/{det.evaluated_items_count} cumplen ({score}%)."
        )
        evidence = (
            f"Elementos que no cumplen ({det.failed_items_count}) — {values['reason']}:\n\n"
            f"{values['failed_items_summary']}"
            if values["failed_items_summary"]
            else f"Elementos que no cumplen ({det.failed_items_count}): {values['reason']}"
        )
        return finding, evidence

    finding = (
        f"En '{det.scope}', el control no cumple "
        f"({det.passed_items_count}/{det.evaluated_items_count} cumplen, {score}%)."
    )
    if values["failed_items_summary"]:
        evidence = (
            f"No cumplen ({det.failed_items_count}) — {values['reason']}:\n\n"
            f"{values['failed_items_summary']}"
        )
    elif det.notes:
        evidence = _clean_text(det.notes, "El control no cumple en este scope.")
    else:
        evidence = f"El control no cumple ({values['reason']})."
    return finding, evidence


def render_rule_template_narrative(
    det: DeterministicRuleResult,
    rule: Dict[str, Any],
    entities_spec: Optional[Dict[str, Any]] = None,
    item_formatter: Optional[Callable[[ItemEvaluation, str, List[str]], str]] = None,
) -> Dict[str, Any]:
    """Renderiza hallazgo y evidencia usando plantillas separadas por estado sin acoplarse a CLI."""
    first_field, first_observed, first_reason = _extract_first_failure_info(det)
    bucket = resolve_template_bucket(det)
    spec_map = entities_spec or {}
    formatter = item_formatter or _default_item_summary

    failed_findings: List[Dict[str, Any]] = []
    item_summaries: List[str] = []

    for item in det.failed_items_details:
        excerpt = item.raw_excerpt if isinstance(item.raw_excerpt, dict) else {}
        ent_key = str(excerpt.get("__entity__") or det.entity or "").strip()
        ent_spec = spec_map.get(ent_key, {}) if isinstance(spec_map, dict) else {}
        ent_type = str(ent_spec.get("entity_type", "collection")).strip().lower()
        ent_cmds = [str(c).strip() for c in ent_spec.get("cli_commands", []) if str(c).strip()]

        observed_map = {chk.field: chk.observed for chk in item.checks if not chk.passed}
        failed_findings.append(
            {
                "id": item.item_id,
                "entity": ent_key,
                "entity_type": ent_type,
                **excerpt,
                "observed": observed_map,
            }
        )
        item_summaries.append(formatter(item, ent_type, ent_cmds))

    values: Dict[str, Any] = {
        "rule_id": det.rule_id,
        "title": det.title,
        "scope": det.scope,
        "entity": det.entity,
        "status": det.status,
        "template_bucket": bucket,
        "requirement": det.requirement,
        "compliance_score": round(det.compliance_score, 2),
        "total_in_scope": det.total_items_in_scope,
        "evaluated_count": det.evaluated_items_count,
        "passed_count": det.passed_items_count,
        "failed_count": det.failed_items_count,
        "field": first_field,
        "observed": first_observed,
        "reason": first_reason,
        "failed_ids_sample": det.failed_item_ids,
        "passed_ids_sample": det.passed_items_sample,
        "failed_ids_count": len(det.failed_item_ids),
        "failed_findings": failed_findings,
        "failed_items_summary": "\n\n".join(item_summaries),
    }

    tpl_cfg = rule.get("output_template") if isinstance(rule.get("output_template"), dict) else {}
    state_tpl = tpl_cfg.get(bucket) if isinstance(tpl_cfg.get(bucket), dict) else {}
    default_finding, default_evidence = _default_templates_for_bucket(bucket, values, det)

    finding_tpl = str(
        state_tpl.get("summary")
        or state_tpl.get("finding")
        or state_tpl.get("finding_translation")
        or tpl_cfg.get("summary")
        or tpl_cfg.get("finding")
        or default_finding
    )
    evidence_tpl = str(
        state_tpl.get("evidence")
        or state_tpl.get("evidence_summary")
        or tpl_cfg.get("evidence")
        or default_evidence
    )

    evidence_tpl = str(
        state_tpl.get("evidence")
        or state_tpl.get("evidence_summary")
        or tpl_cfg.get("evidence")
        or default_evidence
    )

    safe_vals = _SafeDict(values)
    return {
        "rule_id": det.rule_id,
        "template_bucket": bucket,
        "finding_translation": finding_tpl.format_map(safe_vals),
        "evidence_summary": evidence_tpl.format_map(safe_vals),
        "failed_findings_detail": values["failed_findings"],
    }

