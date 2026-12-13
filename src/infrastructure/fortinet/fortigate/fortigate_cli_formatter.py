from __future__ import annotations

from typing import Any, List

from src.domain.models import ItemEvaluation


def _format_cli_token(token: Any) -> str:
    text = str(token).strip()
    if not text:
        return '""'
    if any(ch.isspace() for ch in text) or '"' in text:
        escaped = text.replace('"', '\\"')
        return f'"{escaped}"'
    return text


def _format_cli_value(value: Any) -> str:
    if isinstance(value, list):
        return " ".join(_format_cli_token(v) for v in value)
    return _format_cli_token(value)


def format_fortigate_failed_item(
    item: ItemEvaluation,
    entity_type: str = "collection",
    cli_commands: List[str] | None = None,
) -> str:
    """Formatea un ítem fallido como bloque CLI de FortiGate para vistas previas y reportes."""
    cmds = [str(c).strip() for c in (cli_commands or []) if str(c).strip()]
    header = cmds[0] if cmds else entity_type
    failed_checks = [chk for chk in item.checks if not chk.passed]

    lines: List[str] = []
    if header.startswith("config "):
        lines.append(header)
    else:
        lines.append(f"config {header}")

    if entity_type != "single_record":
        lines.append(f"    edit {_format_cli_token(item.item_id)}")
        indent = "        "
    else:
        indent = "    "

    if failed_checks:
        for chk in failed_checks:
            field_name = str(chk.field or "").strip()
            if not field_name or field_name == "__entity__":
                continue
            expected_val = chk.expected
            if expected_val is not None:
                lines.append(f"{indent}set {field_name} {_format_cli_value(expected_val)}")
            else:
                lines.append(f"{indent}# revisar {field_name} (observado: {_format_cli_value(chk.observed)})")
    else:
        lines.append(f"{indent}# ítem '{item.item_id}' no cumple")

    if entity_type != "single_record":
        lines.append("    next")

    lines.append("end")
    return "\n".join(lines)
