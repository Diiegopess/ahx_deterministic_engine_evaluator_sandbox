from __future__ import annotations

from typing import Any, Dict, List, Protocol

from src.domain.models import DeviceContext


class AuditOutputSinkPort(Protocol):
    """Puerto de salida para persistir los artefactos generados por una auditoría."""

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
        ...
