from __future__ import annotations

import operator as py_op
import re
from typing import Any, Callable, Dict, List


def _parse_version_tuple(version_str: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(version_str or "0"))]
    return tuple(nums) if nums else (0,)


def _to_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, (tuple, set)):
        return list(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        return [tok.strip() for tok in text.split() if tok.strip()]
    return [value]


def _normalize_scalar(value: Any) -> Any:
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "enable", "enabled", "yes", "on", "up"):
            return low
        if low in ("false", "disable", "disabled", "no", "off", "down"):
            return low
        return value.strip()
    return value


def _op_exists(observed: Any, expected: Any = True) -> bool:
    want = True if expected is None else bool(expected)
    present = observed is not None and observed != "" and observed != [] and observed != {}
    return present if want else not present


def _op_is_configured(observed: Any, expected: Any = True) -> bool:
    want = True if expected is None else bool(expected)
    if observed is None:
        configured = False
    elif isinstance(observed, str):
        low = observed.strip().lower()
        configured = bool(low) and low not in ("none", "null", "0.0.0.0", "0.0.0.0/0", "0.0.0.0 0.0.0.0")
    elif isinstance(observed, (list, dict, tuple, set)):
        configured = len(observed) > 0
    else:
        configured = True
    return configured if want else not configured


def _op_equals(observed: Any, expected: Any) -> bool:
    if isinstance(observed, list) and not isinstance(expected, list):
        exp_items = _to_list(expected)
        obs_norm = {_normalize_scalar(x) for x in observed}
        exp_norm = {_normalize_scalar(x) for x in exp_items}
        return obs_norm == exp_norm
    return _normalize_scalar(observed) == _normalize_scalar(expected)


def _op_not_equals(observed: Any, expected: Any) -> bool:
    return not _op_equals(observed, expected)


def _op_in(observed: Any, expected: Any) -> bool:
    allowed = _to_list(expected)
    allowed_norm = {_normalize_scalar(x) for x in allowed}
    if isinstance(observed, list):
        obs_norm = {_normalize_scalar(x) for x in observed}
        return len(obs_norm) > 0 and obs_norm.issubset(allowed_norm)
    return _normalize_scalar(observed) in allowed_norm


def _op_not_in(observed: Any, expected: Any) -> bool:
    forbidden = _to_list(expected)
    forbidden_norm = {_normalize_scalar(x) for x in forbidden}
    if isinstance(observed, list):
        obs_norm = {_normalize_scalar(x) for x in observed}
        return obs_norm.isdisjoint(forbidden_norm)
    return _normalize_scalar(observed) not in forbidden_norm


def _op_contains(observed: Any, expected: Any) -> bool:
    if isinstance(observed, list):
        obs_norm = {_normalize_scalar(x) for x in observed}
        return _normalize_scalar(expected) in obs_norm
    if isinstance(observed, str) and expected is not None:
        return str(expected).lower() in observed.lower()
    return False


def _op_not_contains(observed: Any, expected: Any) -> bool:
    return not _op_contains(observed, expected)


def _op_contains_any(observed: Any, expected: Any) -> bool:
    targets = {_normalize_scalar(x) for x in _to_list(expected)}
    if not targets:
        return False
    if isinstance(observed, list):
        obs_set = {_normalize_scalar(x) for x in observed}
        return not obs_set.isdisjoint(targets)
    if isinstance(observed, str):
        obs_tokens = {_normalize_scalar(x) for x in _to_list(observed)}
        if not obs_tokens.isdisjoint(targets):
            return True
        return any(str(t) in observed.lower() for t in targets)
    return _normalize_scalar(observed) in targets


def _op_not_contains_any(observed: Any, expected: Any) -> bool:
    return not _op_contains_any(observed, expected)


def _op_contains_none(observed: Any, expected: Any) -> bool:
    return not _op_contains_any(observed, expected)


def _op_contains_all(observed: Any, expected: Any) -> bool:
    targets = {_normalize_scalar(x) for x in _to_list(expected)}
    if not targets:
        return True
    if isinstance(observed, list):
        obs_set = {_normalize_scalar(x) for x in observed}
        return targets.issubset(obs_set)
    if isinstance(observed, str):
        obs_tokens = {_normalize_scalar(x) for x in _to_list(observed)}
        return targets.issubset(obs_tokens)
    return False


def _op_not_starts_with_any(observed: Any, expected: Any) -> bool:
    if observed is None:
        return True
    text = str(observed).strip().lower()
    prefixes = [str(p).strip().lower() for p in _to_list(expected) if str(p).strip()]
    return not any(text.startswith(pfx) for pfx in prefixes)


def _op_collection_any(observed: Any, expected: Any) -> bool:
    items: List[Dict[str, Any]] = []
    if isinstance(observed, dict):
        entries = observed.get("__entries__", observed)
        if isinstance(entries, dict):
            items = [v for v in entries.values() if isinstance(v, dict)]
        elif isinstance(entries, list):
            items = [v for v in entries if isinstance(v, dict)]
    elif isinstance(observed, list):
        items = [v for v in observed if isinstance(v, dict)]

    if not items or not isinstance(expected, dict):
        return False

    sub_checks = expected.get("checks", [])
    sub_logic = str(expected.get("logic") or "AND").strip().upper()
    if not isinstance(sub_checks, list) or not sub_checks:
        return False

    for item in items:
        results = []
        for chk in sub_checks:
            if not isinstance(chk, dict):
                continue
            field = str(chk.get("field") or "").strip()
            op = str(chk.get("operator") or chk.get("op") or "equals").strip()
            val = chk.get("value") if "value" in chk else chk.get("expected")
            obs_val = item.get(field)
            results.append(evaluate_operator(op, obs_val, val))
        if not results:
            continue
        matched = any(results) if sub_logic == "OR" else all(results)
        if matched:
            return True
    return False


def _numeric_compare(observed: Any, expected: Any, cmp_fn: Callable[[float, float], bool]) -> bool:
    try:
        return cmp_fn(float(observed), float(expected))
    except (TypeError, ValueError):
        return False


def _op_in_range(observed: Any, expected: Any) -> bool:
    try:
        val = float(observed)
        if isinstance(expected, (list, tuple)) and len(expected) == 2:
            low, high = float(expected[0]), float(expected[1])
            return low <= val <= high
        if isinstance(expected, dict):
            low = float(expected.get("min", float("-inf")))
            high = float(expected.get("max", float("inf")))
            return low <= val <= high
    except (TypeError, ValueError):
        return False
    return False


def _op_regex_match(observed: Any, expected: Any) -> bool:
    if observed is None or expected is None:
        return False
    try:
        return re.search(str(expected), str(observed)) is not None
    except re.error:
        return False


def _version_compare(observed: Any, expected: Any, cmp_fn: Callable[[tuple[int, ...], tuple[int, ...]], bool]) -> bool:
    if not observed or not expected:
        return False
    v_obs = _parse_version_tuple(str(observed))
    v_exp = _parse_version_tuple(str(expected))
    max_len = max(len(v_obs), len(v_exp))
    v_obs = v_obs + (0,) * (max_len - len(v_obs))
    v_exp = v_exp + (0,) * (max_len - len(v_exp))
    return cmp_fn(v_obs, v_exp)


OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    "exists": _op_exists,
    "is_configured": _op_is_configured,
    "eq": _op_equals,
    "equals": _op_equals,
    "==": _op_equals,
    "ne": _op_not_equals,
    "neq": _op_not_equals,
    "not_equals": _op_not_equals,
    "!=": _op_not_equals,
    "in": _op_in,
    "not_in": _op_not_in,
    "contains": _op_contains,
    "not_contains": _op_not_contains,
    "contains_any": _op_contains_any,
    "not_contains_any": _op_not_contains_any,
    "contains_none": _op_contains_none,
    "contains_all": _op_contains_all,
    "not_starts_with_any": _op_not_starts_with_any,
    "collection_any": _op_collection_any,
    "gt": lambda o, e: _numeric_compare(o, e, py_op.gt),
    ">": lambda o, e: _numeric_compare(o, e, py_op.gt),
    "gte": lambda o, e: _numeric_compare(o, e, py_op.ge),
    ">=": lambda o, e: _numeric_compare(o, e, py_op.ge),
    "lt": lambda o, e: _numeric_compare(o, e, py_op.lt),
    "<": lambda o, e: _numeric_compare(o, e, py_op.lt),
    "lte": lambda o, e: _numeric_compare(o, e, py_op.le),
    "<=": lambda o, e: _numeric_compare(o, e, py_op.le),
    "in_range": _op_in_range,
    "regex": _op_regex_match,
    "regex_match": _op_regex_match,
    "version_gte": lambda o, e: _version_compare(o, e, py_op.ge),
    "version_gt": lambda o, e: _version_compare(o, e, py_op.gt),
    "version_lte": lambda o, e: _version_compare(o, e, py_op.le),
    "version_lt": lambda o, e: _version_compare(o, e, py_op.lt),
    "version_eq": lambda o, e: _version_compare(o, e, py_op.eq),
}


def evaluate_operator(operator_name: str, observed: Any, expected: Any) -> bool:
    """Evalúa un operador determinista de forma agnóstica."""
    key = str(operator_name or "equals").strip().lower()
    fn = OPERATORS.get(key)
    if fn is None:
        return False
    return fn(observed, expected)
