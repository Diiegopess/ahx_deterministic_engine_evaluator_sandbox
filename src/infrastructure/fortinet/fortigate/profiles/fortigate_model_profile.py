from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class FortiGateModelProfile:
    """Perfil de capacidades y metadatos para variantes de FortiGate."""

    model_key: str
    display_name: str
    supports_vdoms: bool = True
    supports_sdwan: bool = True
    internal_vlink_prefixes: tuple[str, ...] = ("npu",)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_key": self.model_key,
            "display_name": self.display_name,
            "supports_vdoms": self.supports_vdoms,
            "supports_sdwan": self.supports_sdwan,
            "internal_vlink_prefixes": list(self.internal_vlink_prefixes),
        }

    @classmethod
    def from_metadata(cls, meta: Optional[Dict[str, Any]] = None) -> "FortiGateModelProfile":
        data = meta or {}
        raw_model = str(data.get("model") or "").strip()
        low_model = raw_model.lower()

        if "fortigate-cloud-sandbox" in low_model or "sandbox" in low_model:
            return cls(
                model_key="fortigate-cloud-sandbox",
                display_name=raw_model or "FortiGate Cloud Sandbox",
                supports_vdoms=True,
                supports_sdwan=True,
            )

        if low_model.startswith("fg") or "fortigate" in low_model:
            return cls(
                model_key=low_model or "fortigate-generic",
                display_name=raw_model or "FortiGate",
                supports_vdoms=True,
                supports_sdwan=True,
            )

        return cls(
            model_key="fortigate-generic",
            display_name=raw_model or "FortiGate",
            supports_vdoms=True,
            supports_sdwan=True,
        )
