from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from src.domain.extractor import EntityExtractor
from src.domain.metrics import AuditMetrics, Stopwatch
from src.domain.models import DeviceContext, ItemEvaluation
from src.domain.rule_resolver import DeterministicRuleResolver
from src.domain.template_renderer import render_rule_template_narrative
from src.ports.audit_output_sink import AuditOutputSinkPort
from src.ports.config_parser import ConfigParserPort
from src.ports.config_source import ConfigSourcePort
from src.ports.entity_synthesizer import EntitySynthesizerPort
from src.ports.rule_provider import RuleProviderPort
from src.ports.schema_provider import SchemaProviderPort
from src.ports.scope_resolver import ScopeResolverPort


class RunAuditUseCase:
    """Caso de uso agnóstico que orquesta parseo, ámbitos, extracción y evaluación determinista."""

    def __init__(
        self,
        config_source: ConfigSourcePort,
        config_parser: ConfigParserPort,
        scope_resolver: ScopeResolverPort,
        schema_provider: SchemaProviderPort,
        rule_provider: RuleProviderPort,
        output_sink: AuditOutputSinkPort,
        item_formatter: Optional[Callable[[ItemEvaluation, str, List[str]], str]] = None,
        entity_synthesizer: Optional[EntitySynthesizerPort] = None,
    ) -> None:
        self.config_source = config_source
        self.config_parser = config_parser
        self.scope_resolver = scope_resolver
        self.schema_provider = schema_provider
        self.rule_provider = rule_provider
        self.output_sink = output_sink
        self.item_formatter = item_formatter
        self.entity_synthesizer = entity_synthesizer

    def execute(self) -> Dict[str, Any]:
        total_sw = Stopwatch()
        metrics = AuditMetrics()

        raw_cfg = self.config_source.load_config()
        entities_spec = self.schema_provider.get_entities_spec()
        rules = self.rule_provider.get_rules()

        parse_sw = Stopwatch()
        parsed_ast = self.config_parser.parse(raw_cfg.content, source_name=raw_cfg.source_name)
        device: DeviceContext = self.scope_resolver.resolve_device_context(
            parsed_ast=parsed_ast,
            source_name=raw_cfg.source_name,
        )
        metrics.parse_ms = parse_sw.elapsed_ms()

        extract_sw = Stopwatch()
        extractor = EntityExtractor(entities_spec=entities_spec)
        extracted_by_scope = extractor.extract_all_by_scope(device=device)
        if self.entity_synthesizer is not None:
            extracted_by_scope = self.entity_synthesizer.synthesize_by_scope(
                extracted_by_scope=extracted_by_scope,
                parsed_ast=parsed_ast,
                device=device,
            )
        metrics.extract_ms = extract_sw.elapsed_ms()

        resolver = DeterministicRuleResolver(entities_spec=entities_spec)
        os_version = device.os_version or "0.0.0"

        eval_sw = Stopwatch()
        evaluation_results: List[Dict[str, Any]] = []
        template_responses: List[Dict[str, Any]] = []

        for rule in rules:
            if not isinstance(rule, dict):
                continue

            scopes = self._resolve_rule_scopes(rule, device, extracted_by_scope)
            for scope_name in scopes:
                scope_entities = extracted_by_scope.get(scope_name, {})
                entity_name = str(rule.get("entity", ""))
                records = self._get_records_for_entity(scope_entities, entity_name)

                det_result = resolver.evaluate_rule(
                    rule=rule,
                    records=records,
                    scope_name=scope_name,
                    all_entities_by_scope=scope_entities,
                    os_version=os_version,
                )
                evaluation_results.append(det_result.to_dict())

                narrative = render_rule_template_narrative(
                    det=det_result,
                    rule=rule,
                    entities_spec=entities_spec,
                    item_formatter=self.item_formatter,
                )
                template_responses.append(narrative)

                metrics.total_controls_evaluated += 1
                metrics.record_control(
                    rule_id=det_result.rule_id,
                    scope=det_result.scope,
                    status=det_result.status,
                    eval_ms=det_result.eval_ms,
                    items_evaluated=det_result.evaluated_items_count,
                )

        metrics.deterministic_eval_ms = eval_sw.elapsed_ms()
        metrics.total_elapsed_ms = total_sw.elapsed_ms()

        report_payload = self._build_report_payload(
            source_name=raw_cfg.source_name,
            device=device,
            evaluation_results=evaluation_results,
        )
        metrics_payload = metrics.to_dict()

        saved_paths = self.output_sink.save_audit_outputs(
            source_name=raw_cfg.source_name,
            device=device,
            parsed_ast=parsed_ast,
            extracted_by_scope=extracted_by_scope,
            evaluation_results=evaluation_results,
            template_responses=template_responses,
            report_payload=report_payload,
            metrics_payload=metrics_payload,
        )

        return {
            "source_name": raw_cfg.source_name,
            "device": device.to_dict(),
            "os_version": os_version,
            "evaluation_results": evaluation_results,
            "template_responses": template_responses,
            "report": report_payload,
            "metrics": metrics_payload,
            "saved": saved_paths,
        }

    @staticmethod
    def _resolve_rule_scopes(
        rule: Dict[str, Any],
        device: DeviceContext,
        extracted_by_scope: Dict[str, Dict[str, List[Dict[str, Any]]]],
    ) -> List[str]:
        declared_scope = str(rule.get("scope") or "global").strip()
        partition_scopes = [s.name for s in device.scopes if s.kind != "global"]
        all_scopes = list(extracted_by_scope.keys()) or [s.name for s in device.scopes] or ["global"]

        low = declared_scope.lower()
        if low in ("global", "system_global"):
            if "global" in all_scopes:
                return ["global"]
            return [all_scopes[0]]

        if low in ("per_scope", "each_scope", "all_scopes", "partition", "per_partition", "vdom", "per_vdom"):
            if partition_scopes:
                return partition_scopes
            return [s for s in all_scopes if s != "global"] or all_scopes

        if declared_scope in all_scopes:
            return [declared_scope]

        return [declared_scope] if declared_scope else all_scopes

    @staticmethod
    def _get_records_for_entity(
        scope_entities: Dict[str, List[Dict[str, Any]]],
        entity_name: str,
    ) -> List[Dict[str, Any]]:
        if not entity_name:
            return []
        records = scope_entities.get(entity_name)
        if isinstance(records, list):
            return records
        return []

    @staticmethod
    def _build_report_payload(
        source_name: str,
        device: DeviceContext,
        evaluation_results: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        total = len(evaluation_results)
        passed = sum(1 for r in evaluation_results if r.get("status") == "PASSED")
        failed = sum(1 for r in evaluation_results if r.get("status") == "FAILED")
        not_applicable = sum(1 for r in evaluation_results if r.get("status") == "NOT_APPLICABLE")

        applicable = [r for r in evaluation_results if r.get("status") != "NOT_APPLICABLE"]
        overall_score = (
            sum(float(r.get("compliance_score", 0.0)) for r in applicable) / len(applicable)
            if applicable
            else 100.0
        )

        return {
            "source_name": source_name,
            "device": {
                "device_id": device.device_id,
                "vendor": device.vendor,
                "model": device.model,
                "serial": device.serial,
                "os_family": device.os_family,
                "os_version": device.os_version,
                "hostname": device.hostname,
                "is_partitioned": device.is_partitioned,
                "scopes": [s.name for s in device.scopes],
                "interfaces_count": len(device.interfaces),
            },
            "summary": {
                "total_controls": total,
                "passed": passed,
                "failed": failed,
                "not_applicable": not_applicable,
                "overall_compliance_score": round(overall_score, 2),
            },
            "results": evaluation_results,
        }
