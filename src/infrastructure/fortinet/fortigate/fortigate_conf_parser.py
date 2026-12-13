from __future__ import annotations

import re
import shlex
from typing import Any, Dict, List, Optional, Tuple

from src.infrastructure.fortinet.fortigate.profiles.fortigate_model_profile import FortiGateModelProfile
from src.ports.config_parser import ConfigParserPort


_HEADER_KV_RE = re.compile(r"#\s*([A-Za-z0-9_-]+)\s*[:=]\s*(.+)")
_CONFIG_VDOM_RE = re.compile(r"^config\s+vdom\s*$", re.IGNORECASE)
_EDIT_RE = re.compile(r"^edit\s+(.+)$", re.IGNORECASE)
_SET_RE = re.compile(r"^set\s+(.+)$", re.IGNORECASE)
_UNSET_RE = re.compile(r"^unset\s+(.+)$", re.IGNORECASE)
_CONFIG_RE = re.compile(r"^config\s+(.+)$", re.IGNORECASE)
_NEXT_RE = re.compile(r"^next\s*$", re.IGNORECASE)
_END_RE = re.compile(r"^end\s*$", re.IGNORECASE)


def _unquote(token: str) -> str:
    t = token.strip()
    if len(t) >= 2 and ((t.startswith('"') and t.endswith('"')) or (t.startswith("'") and t.endswith("'"))):
        return t[1:-1]
    return t


def _split_cli_tokens(raw_line: str) -> List[str]:
    try:
        return shlex.split(raw_line, posix=True)
    except ValueError:
        return [_unquote(part) for part in raw_line.strip().split() if part.strip()]


def _parse_value_tokens(tokens: List[str]) -> Any:
    if not tokens:
        return ""
    if len(tokens) == 1:
        val = tokens[0]
        if val.lower() == "enable":
            return "enable"
        if val.lower() == "disable":
            return "disable"
        return val
    return " ".join(tokens)


class FortiGateConfParser(ConfigParserPort):
    """Parsea configuraciones CLI de FortiGate (FortiOS) en un árbol normalizado en memoria."""

    def __init__(self, entities_spec: Optional[Dict[str, Any]] = None) -> None:
        self.entities_spec: Dict[str, Any] = dict(entities_spec or {})

    def parse(self, raw_content: str, source_name: str = "") -> Dict[str, Any]:
        metadata = self._extract_metadata(raw_content, source_name)
        global_tree: Dict[str, Any] = {}
        vdoms_tree: Dict[str, Dict[str, Any]] = {}
        detected_vdoms: List[str] = []

        stack: List[Tuple[str, Optional[str], Optional[Dict[str, Any]]]] = []
        current_vdom: Optional[str] = None
        in_vdom_block = False

        def active_root() -> Dict[str, Any]:
            if current_vdom:
                return vdoms_tree.setdefault(current_vdom, {})
            return global_tree

        for raw_line in raw_content.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            if line.startswith("#"):
                m = _HEADER_KV_RE.match(line)
                if m:
                    key = m.group(1).strip().lower()
                    val = _unquote(m.group(2).strip())
                    if key in {"config-version", "version"} and "version" not in metadata:
                        metadata["version"] = self._normalize_version(val)
                    elif key in {"model", "device-model"} and "model" not in metadata:
                        metadata["model"] = val
                    elif key == "build" and "build" not in metadata:
                        metadata["build"] = val
                continue

            if _CONFIG_VDOM_RE.match(line) and not stack:
                in_vdom_block = True
                current_vdom = None
                continue

            if in_vdom_block and not stack:
                m_edit = _EDIT_RE.match(line)
                if m_edit:
                    vdom_name = _unquote(m_edit.group(1).strip())
                    current_vdom = vdom_name
                    vdoms_tree.setdefault(vdom_name, {})
                    if vdom_name not in detected_vdoms:
                        detected_vdoms.append(vdom_name)
                    continue
                if _NEXT_RE.match(line):
                    current_vdom = None
                    continue
                if _END_RE.match(line):
                    in_vdom_block = False
                    current_vdom = None
                    continue

            m_cfg = _CONFIG_RE.match(line)
            if m_cfg:
                section_name = _unquote(m_cfg.group(1).strip())
                parent_dict = stack[-1][2] if stack else active_root()
                assert parent_dict is not None
                sec_dict = parent_dict.get(section_name)
                if not isinstance(sec_dict, dict):
                    sec_dict = {}
                    parent_dict[section_name] = sec_dict
                stack.append(("section", section_name, sec_dict))
                continue

            m_edit = _EDIT_RE.match(line)
            if m_edit and stack and stack[-1][0] == "section":
                entry_key = _unquote(m_edit.group(1).strip())
                sec_dict = stack[-1][2]
                assert sec_dict is not None
                entries_map = sec_dict.setdefault("__entries__", {})
                entry_dict = entries_map.get(entry_key)
                if not isinstance(entry_dict, dict):
                    entry_dict = {"_id": entry_key, "name": entry_key}
                    entries_map[entry_key] = entry_dict
                stack.append(("entry", entry_key, entry_dict))
                continue

            m_set = _SET_RE.match(line)
            if m_set and stack:
                tokens = _split_cli_tokens(m_set.group(1).strip())
                if tokens:
                    field_name = tokens[0]
                    target_dict = stack[-1][2]
                    assert target_dict is not None
                    target_dict[field_name] = _parse_value_tokens(tokens[1:])
                continue

            m_unset = _UNSET_RE.match(line)
            if m_unset and stack:
                tokens = _split_cli_tokens(m_unset.group(1).strip())
                if tokens:
                    target_dict = stack[-1][2]
                    assert target_dict is not None
                    target_dict[tokens[0]] = None
                continue

            if (_NEXT_RE.match(line) or _END_RE.match(line)) and stack:
                stack.pop()
                continue

        if "version" not in metadata:
            metadata["version"] = "7.4.0"
        if "model" not in metadata:
            metadata["model"] = "FortiGate"

        profile = FortiGateModelProfile.from_metadata(metadata)
        metadata["model_profile"] = profile.to_dict()

        if not profile.supports_vdoms:
            detected_vdoms = []
            vdoms_tree = {}

        return {
            "source_name": source_name,
            "metadata": metadata,
            "vdoms_detected": detected_vdoms,
            "global": global_tree,
            "vdoms": vdoms_tree,
        }

    def _extract_metadata(self, raw_content: str, source_name: str) -> Dict[str, Any]:
        meta: Dict[str, Any] = {}
        head_lines = raw_content.splitlines()[:40]
        joined_head = "\n".join(head_lines)

        ver_match = re.search(r"config-version\s*=\s*([A-Za-z0-9_.-]+)", joined_head, re.IGNORECASE)
        if ver_match:
            meta["version"] = self._normalize_version(ver_match.group(1))
        else:
            fname_ver = re.search(r"(\d+[-.]\d+(?:[-.]\d+)?)", source_name)
            if fname_ver:
                meta["version"] = self._normalize_version(fname_ver.group(1))

        model_match = re.search(r"\b(FGT[A-Za-z0-9_-]*|FortiGate[-A-Za-z0-9_]*)\b", joined_head, re.IGNORECASE)
        if model_match:
            meta["model"] = model_match.group(1)

        build_match = re.search(r"-FW-build(\d+)", joined_head, re.IGNORECASE)
        if build_match:
            meta["build"] = build_match.group(1)

        return meta

    @staticmethod
    def _normalize_version(raw_ver: str) -> str:
        cleaned = raw_ver.split("-FW", 1)[0]
        nums = re.findall(r"\d+", cleaned)
        if not nums:
            return "7.4.0"
        if len(nums) == 1:
            return f"{nums[0]}.0.0"
        if len(nums) == 2:
            return f"{nums[0]}.{nums[1]}.0"
        return ".".join(nums[:4])
