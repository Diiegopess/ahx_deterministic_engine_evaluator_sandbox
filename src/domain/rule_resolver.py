from __future__ import annotations

import copy
import re
import time
from typing import Any, Dict, List, Optional

from src.domain.models import CheckResult, DeterministicRuleResult, ItemEvaluation
from src.domain.operators import evaluate_operator


class DeterministicRuleResolver:
    """Motor determinista y agnóstico para evaluar reglas declarativas sobre entidades."""

    def __init__(self, entities_spec: Optional[Dict[str, Any]] = None) -> None:
        raw_spec = dict(entities_spec or {})
        if isinstance(raw_spec.get("entities"), dict):
            raw_spec = dict(raw_spec["entities"])
        self.entities_spec: Dict[str, Any] = raw_spec

    def evaluate_rule(
        self,
        rule: Dict[str, Any],
        records: List[Dict[str, Any]],
        scope_name: str = "global",
        all_entities_by_scope: Optional[Dict[str, List[Dict[str, Any]]]] = None,
        os_version: str = "0.0.0",
    ) -> DeterministicRuleResult:
        start = time.perf_counter()

        rule_id = str(rule.get("id") or rule.get("rule_id") or "UNKNOWN_RULE")
        title = str(rule.get("title") or rule.get("name") or rule_id)
        entity = str(rule.get("entity") or "")
        notes: List[str] = []

        eval_cfg = rule.get("evaluation")
        if not isinstance(eval_cfg, dict):
            eval_cfg = rule

        raw_where = eval_cfg.get("where")
        where_clauses = self._normalize_where(raw_where)

        checks_spec = eval_cfg.get("checks")
        if not isinstance(checks_spec, list):
            checks_spec = []

        rule_logic = str(eval_cfg.get("logic") or "AND").strip().upper()
        quantifier = str(eval_cfg.get("quantifier") or "all").strip().lower()
        requirement = str(
            eval_cfg.get("requirement")
            or rule.get("requirement")
            or f"quantifier={quantifier}"
        )

        entity_spec = self.entities_spec.get(entity, {}) if isinstance(self.entities_spec, dict) else {}
        id_alias = entity_spec.get("id_alias") if isinstance(entity_spec, dict) else None

        precond = rule.get("precondition")
        if isinstance(precond, dict) and not self._matches_precondition(
            precondition=precond,
            records=records,
            all_entities_by_scope=all_entities_by_scope,
            os_version=os_version,
        ):
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return DeterministicRuleResult(
                rule_id=rule_id,
                title=title,
                entity=entity,
                scope=scope_name,
                status="NOT_APPLICABLE",
                quantifier=quantifier,
                requirement=requirement,
                total_items_in_scope=len(records),
                evaluated_items_count=0,
                passed_items_count=0,
                failed_items_count=0,
                compliance_score=100.0,
                notes=["Precondición de la regla no cumplida."],
                eval_ms=elapsed_ms,
            )

        total_in_scope = len(records)
        matched_items: List[tuple[str, Dict[str, Any], List[CheckResult], bool]] = []

        for idx, rec in enumerate(records):
            if not isinstance(rec, dict):
                continue
            item_id = self._extract_item_identity(rec, idx=idx, id_alias=id_alias)
            matched_where, where_reasons = self._matches_where(
                record=rec,
                where_clauses=where_clauses,
                all_entities_by_scope=all_entities_by_scope,
                os_version=os_version,
            )
            if not matched_where:
                if where_reasons:
                    notes.extend(where_reasons)
                continue

            item_checks, item_passed = self._evaluate_check_group(
                checks_spec=checks_spec,
                logic=rule_logic,
                record=rec,
                all_entities_by_scope=all_entities_by_scope,
                os_version=os_version,
            )
            matched_items.append((item_id, rec, item_checks, item_passed))

        evaluated_count = len(matched_items)
        passed_items = [m for m in matched_items if m[3]]
        failed_items = [m for m in matched_items if not m[3]]

        passed_count = len(passed_items)
        failed_count = len(failed_items)

        status, score = self._apply_quantifier(
            quantifier=quantifier,
            evaluated_count=evaluated_count,
            passed_count=passed_count,
            failed_count=failed_count,
        )

        failed_ids = [m[0] for m in failed_items[:50]]
        passed_sample = [m[0] for m in passed_items[:20]]

        failed_details: List[ItemEvaluation] = []
        for item_id, rec, item_checks, _ in failed_items[:50]:
            excerpt = {
                k: v
                for k, v in rec.items()
                if not str(k).startswith("__") and not isinstance(v, (dict, list))
            }
            if entity:
                excerpt["__entity__"] = entity
            failed_details.append(
                ItemEvaluation(
                    item_id=item_id,
                    matched_where=True,
                    passed=False,
                    checks=item_checks,
                    raw_excerpt=excerpt,
                )
            )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return DeterministicRuleResult(
            rule_id=rule_id,
            title=title,
            entity=entity,
            scope=scope_name,
            status=status,
            quantifier=quantifier,
            requirement=requirement,
            total_items_in_scope=total_in_scope,
            evaluated_items_count=evaluated_count,
            passed_items_count=passed_count,
            failed_items_count=failed_count,
            compliance_score=score,
            failed_item_ids=failed_ids,
            failed_items_details=failed_details,
            passed_items_sample=passed_sample,
            notes=notes[:20],
            eval_ms=elapsed_ms,
        )

    def _evaluate_check_group(
        self,
        checks_spec: List[Any],
        logic: str,
        record: Dict[str, Any],
        all_entities_by_scope: Optional[Dict[str, List[Dict[str, Any]]]],
        os_version: str,
    ) -> tuple[List[CheckResult], bool]:
        if not checks_spec:
            return (
                [
                    CheckResult(
                        field="__entity__",
                        operator="exists",
                        expected=True,
                        observed=True,
                        passed=True,
                        reason="Registro coincide con filtro y la regla no declara checks adicionales.",
                    )
                ],
                True,
            )

        flat_checks: List[CheckResult] = []
        group_outcomes: List[bool] = []

        for chk in checks_spec:
            if not isinstance(chk, dict):
                continue
            if isinstance(chk.get("checks"), list):
                sub_logic = str(chk.get("logic") or "AND").strip().upper()
                sub_results, sub_passed = self._evaluate_check_group(
                    checks_spec=chk["checks"],
                    logic=sub_logic,
                    record=record,
                    all_entities_by_scope=all_entities_by_scope,
                    os_version=os_version,
                )
                flat_checks.extend(sub_results)
                group_outcomes.append(sub_passed)
            else:
                res = self._evaluate_single_check(
                    check_spec=chk,
                    record=record,
                    all_entities_by_scope=all_entities_by_scope,
                    os_version=os_version,
                )
                flat_checks.append(res)
                group_outcomes.append(res.passed)

        if not group_outcomes:
            return flat_checks, True

        overall_passed = any(group_outcomes) if logic == "OR" else all(group_outcomes)
        return flat_checks, overall_passed

    @staticmethod
    def _normalize_where(raw_where: Any) -> List[Dict[str, Any]]:
        if isinstance(raw_where, list):
            return [w for w in raw_where if isinstance(w, dict)]
        if isinstance(raw_where, dict):
            clauses: List[Dict[str, Any]] = []
            for raw_key, val in raw_where.items():
                key_str = str(raw_key).strip()
                m = re.match(r"^([A-Za-z0-9_.-]+)\s*(!=|==|>=|<=|>|<)$", key_str)
                if m:
                    field_name, sym = m.group(1), m.group(2)
                    op = "not_in" if (sym == "!=" and isinstance(val, list)) else (
                        "not_equals" if sym == "!=" else sym
                    )
                    clauses.append({"field": field_name, "operator": op, "value": val})
                else:
                    op = "in" if isinstance(val, list) else "equals"
                    clauses.append({"field": key_str, "operator": op, "value": val})
            return clauses
        return []

    def _matches_precondition(
        self,
        precondition: Dict[str, Any],
        records: List[Dict[str, Any]],
        all_entities_by_scope: Optional[Dict[str, List[Dict[str, Any]]]],
        os_version: str,
    ) -> bool:
        target_entity = str(precondition.get("__entity__") or "").strip()
        cond_fields = {k: v for k, v in precondition.items() if k != "__entity__"}
        if not cond_fields:
            return True

        if target_entity and isinstance(all_entities_by_scope, dict):
            target_recs = all_entities_by_scope.get(target_entity, [])
        else:
            target_recs = records

        if not target_recs:
            return False

        clauses = self._normalize_where(cond_fields)
        for rec in target_recs:
            if not isinstance(rec, dict):
                continue
            ok, _ = self._matches_where(
                record=rec,
                where_clauses=clauses,
                all_entities_by_scope=all_entities_by_scope,
                os_version=os_version,
            )
            if ok:
                return True
        return False

    @staticmethod
    def _apply_quantifier(
        quantifier: str,
        evaluated_count: int,
        passed_count: int,
        failed_count: int,
    ) -> tuple[str, float]:
        if evaluated_count == 0:
            return "NOT_APPLICABLE", 100.0

        score = (passed_count / evaluated_count) * 100.0
        q = quantifier.lower().strip()

        if q in ("none", "none_match", "zero"):
            passed = passed_count == 0
            return ("PASSED" if passed else "FAILED"), (100.0 if passed else 0.0)

        if q in ("any", "at_least_one", "exists"):
            passed = passed_count >= 1
            return ("PASSED" if passed else "FAILED"), (100.0 if passed else score)

        passed = failed_count == 0
        return ("PASSED" if passed else "FAILED"), score

    def _matches_where(
        self,
        record: Dict[str, Any],
        where_clauses: List[Any],
        all_entities_by_scope: Optional[Dict[str, List[Dict[str, Any]]]],
        os_version: str,
    ) -> tuple[bool, List[str]]:
        reasons: List[str] = []
        for clause in where_clauses:
            if not isinstance(clause, dict):
                continue
            res = self._evaluate_single_check(
                check_spec=clause,
                record=record,
                all_entities_by_scope=all_entities_by_scope,
                os_version=os_version,
            )
            if not res.passed:
                if res.reason:
                    reasons.append(res.reason)
                return False, reasons
        return True, reasons

    def _evaluate_single_check(
        self,
        check_spec: Dict[str, Any],
        record: Dict[str, Any],
        all_entities_by_scope: Optional[Dict[str, List[Dict[str, Any]]]],
        os_version: str,
    ) -> CheckResult:
        field_name = str(check_spec.get("field") or check_spec.get("attribute") or "").strip()
        op_name = str(
            check_spec.get("operator") or check_spec.get("op") or "equals"
        ).strip()
        expected = copy.deepcopy(
            check_spec.get("value") if "value" in check_spec else check_spec.get("expected")
        )

        if isinstance(expected, str) and expected.strip().lower() == "__os_version__":
            expected = os_version

        if op_name.lower() in ("exists", "is_present", "present"):
            observed = self._lookup_field(record, field_name, all_entities_by_scope) is not None
            passed = evaluate_operator("exists", observed, expected)
            return CheckResult(
                field=field_name,
                operator=op_name,
                expected=expected if expected is not None else True,
                observed=observed,
                passed=passed,
                reason="" if passed else f"Campo '{field_name}' no presente.",
            )

        observed = self._lookup_field(record, field_name, all_entities_by_scope)
        passed = evaluate_operator(op_name, observed, expected)
        reason = (
            ""
            if passed
            else f"Campo '{field_name}': esperado ({op_name}) {expected!r}, observado {observed!r}."
        )
        return CheckResult(
            field=field_name,
            operator=op_name,
            expected=expected,
            observed=observed,
            passed=passed,
            reason=reason,
        )

    @staticmethod
    def _lookup_field(
        record: Dict[str, Any],
        field_path: str,
        all_entities_by_scope: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> Any:
        if not field_path:
            return None

        if field_path in record:
            return record[field_path]

        if "." in field_path:
            parts = field_path.split(".")
            if (
                parts[0] == "scope_entities"
                and len(parts) >= 3
                and isinstance(all_entities_by_scope, dict)
            ):
                ent_records = all_entities_by_scope.get(parts[1], [])
                if ent_records and isinstance(ent_records[0], dict):
                    return ent_records[0].get(parts[2])

            cur: Any = record
            for part in parts:
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    return None
            return cur

        return None

    @staticmethod
    def _extract_item_identity(
        record: Dict[str, Any],
        idx: int,
        id_alias: Optional[str] = None,
    ) -> str:
        candidates: List[str] = []
        if isinstance(id_alias, str) and id_alias.strip():
            candidates.append(id_alias.strip())
        candidates.extend(["_id", "id", "name", "interface_id", "native_name", "key"])

        for key in candidates:
            val = record.get(key)
            if val is not None and str(val).strip() != "":
                return str(val).strip()
        return f"item_{idx}"
