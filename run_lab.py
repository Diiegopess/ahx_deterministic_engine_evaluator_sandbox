from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.application.run_audit_use_case import RunAuditUseCase
from src.domain.models import DeviceContext, ItemEvaluation, ScopeContext
from src.infrastructure.adapter_registry import AdapterRegistry
from src.infrastructure.shared.file_config_source import FileConfigSource
from src.infrastructure.shared.file_system_output_sink import FilesystemOutputSink
from src.infrastructure.shared.json_rule_provider import JsonRuleProvider
from src.infrastructure.shared.json_schema_provider import JsonSchemaProvider
from src.ports.config_parser import ConfigParserPort
from src.ports.schema_provider import SchemaProviderPort
from src.ports.scope_resolver import ScopeResolverPort


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DEVICE = "fortigate"
DEFAULT_MODE = "catalogo"
CONFIG_EXTENSIONS = {".conf", ".cfg", ".txt", ".json", ".xml", ".yaml", ".yml"}


class SimulatedConfigParser(ConfigParserPort):
    """Parser simulado genérico para dispositivos sin implementación dedicada."""

    def __init__(self, device_id: str) -> None:
        self.device_id = device_id

    def parse(self, raw_content: str, source_name: str = "") -> Dict[str, Any]:
        return {
            "source_name": source_name,
            "metadata": {
                "model": self.device_id,
                "version": "0.0.0",
                "simulated": True,
            },
            "vdoms_detected": [],
            "global": {"_raw_lines_count": len(raw_content.splitlines())},
            "vdoms": {},
        }


class SimulatedScopeResolver(ScopeResolverPort):
    """Resolver de ámbito simulado genérico (ámbito global único)."""

    def __init__(self, device_id: str, vendor: str = "generic") -> None:
        self.device_id = device_id
        self.vendor = vendor

    def resolve_device_context(
        self,
        parsed_ast: Dict[str, Any],
        source_name: str = "",
    ) -> DeviceContext:
        meta = parsed_ast.get("metadata", {}) if isinstance(parsed_ast.get("metadata"), dict) else {}
        hostname = source_name or self.device_id
        return DeviceContext(
            device_id=hostname,
            vendor=self.vendor,
            model=str(meta.get("model") or self.device_id),
            serial=None,
            os_family=self.device_id,
            os_version=str(meta.get("version") or "0.0.0"),
            hostname=hostname,
            is_partitioned=False,
            scopes=[
                ScopeContext(
                    scope_id=f"{hostname}:global",
                    name="global",
                    kind="global",
                    device_id=hostname,
                    is_default=True,
                    config_tree=parsed_ast.get("global", {}) if isinstance(parsed_ast.get("global"), dict) else {},
                )
            ],
            interfaces=[],
            metadata={"source_name": source_name, "simulated": True},
        )


class EmptySchemaProvider(SchemaProviderPort):
    """Proveedor de esquema vacío para simular dispositivos sin JSON de entidades."""

    def get_entities_spec(self) -> Dict[str, Any]:
        return {}


def _simulated_item_formatter(
    item: ItemEvaluation,
    entity_type: str = "collection",
    cli_commands: Optional[List[str]] = None,
) -> str:
    cmds = ", ".join(cli_commands or []) or entity_type
    return f"# [SIMULADO] {cmds} -> item={item.item_id} status={item.status}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ejecuta el motor determinista de auditoría por dispositivo y modo."
    )
    parser.add_argument(
        "--mode",
        default=DEFAULT_MODE,
        choices=["rule", "catalogo"],
        help=f"Modo de evaluación: 'rule' o 'catalogo' (por defecto: '{DEFAULT_MODE}').",
    )
    parser.add_argument(
        "--device",
        default=DEFAULT_DEVICE,
        help=f"Dispositivo objetivo (por defecto: '{DEFAULT_DEVICE}').",
    )
    return parser.parse_args()


def resolve_device_root_file(base_dir: Path, device_id: str, vendor: str = "") -> Path:
    """Busca el archivo ubicado en la raíz de la carpeta del dispositivo."""
    dev = device_id.strip().lower()
    vnd = vendor.strip().lower()

    candidate_dirs: List[Path] = []
    if vnd:
        candidate_dirs.append(base_dir / "conf_input" / vnd / dev)
    candidate_dirs.append(base_dir / "conf_input" / dev)

    for folder in candidate_dirs:
        if not folder.exists() or not folder.is_dir():
            continue

        files = sorted(
            p
            for p in folder.iterdir()
            if p.is_file()
            and not p.name.startswith(".")
            and p.suffix.lower() in CONFIG_EXTENSIONS
        )
        if files:
            return files[0]

    searched = ", ".join(str(d) for d in candidate_dirs)
    raise FileNotFoundError(
        f"No se encontró ningún archivo de configuración en la raíz para '{device_id}'. "
        f"Rutas revisadas: {searched}"
    )


def resolve_rule_file(base_dir: Path, mode: str) -> Path:
    """Resuelve el archivo de catálogo o regla fuera de la carpeta del dispositivo."""
    benchmarks_dir = base_dir / "data" / "benchmarks"
    if mode == "catalogo":
        return benchmarks_dir / "rule_catalog_input.json"
    return benchmarks_dir / "rule_input.json"


def _rel_path(path: Path, base_dir: Path) -> str:
    try:
        return str(path.relative_to(base_dir))
    except ValueError:
        return str(path)


def print_execution_summary(
    result: Dict[str, Any],
    conf_path: Path,
    rule_path: Path,
    mode: str,
    simulated: bool,
) -> None:
    report = result.get("report", {}) if isinstance(result.get("report"), dict) else {}
    device_info = report.get("device", {}) if isinstance(report.get("device"), dict) else {}
    summary = report.get("summary", {}) if isinstance(report.get("summary"), dict) else {}
    metrics = result.get("metrics", {}) if isinstance(result.get("metrics"), dict) else {}
    saved = result.get("saved", {}) if isinstance(result.get("saved"), dict) else {}

    scopes = ", ".join(device_info.get("scopes", [])) or "global"
    adapter_label = "SIMULADO (genérico)" if simulated else "NATIVO (AdapterRegistry)"

    print("\n" + "=" * 68)
    print(" EJECUCIÓN COMPLETADA - MOTOR DETERMINISTA DE AUDITORÍA")
    print("=" * 68)
    print(f" Modo             : {mode}")
    print(f" Adaptador        : {adapter_label}")
    print(f" Archivo config   : {_rel_path(conf_path, BASE_DIR)}")
    print(f" Archivo reglas   : {_rel_path(rule_path, BASE_DIR)}")
    print("-" * 68)
    print(
        f" Dispositivo      : {device_info.get('hostname', 'N/A')} "
        f"({device_info.get('vendor', 'N/A')} / {device_info.get('model', 'N/A')} "
        f"v{device_info.get('os_version', '0.0.0')})"
    )
    print(f" Ámbitos (scopes) : {scopes} | Interfaces: {device_info.get('interfaces_count', 0)}")
    print("-" * 68)
    print(f" Controles eval.  : {summary.get('total_controls', 0)}")
    print(f"   - PASSED       : {summary.get('passed', 0)}")
    print(f"   - FAILED       : {summary.get('failed', 0)}")
    print(f"   - N/A          : {summary.get('not_applicable', 0)}")
    print(f" Cumplimiento     : {summary.get('overall_compliance_score', 0.0)}%")
    if "total_elapsed_ms" in metrics:
        print(f" Tiempo total     : {metrics.get('total_elapsed_ms')} ms")
    print("-" * 68)
    print(f" Artefactos       : {len(saved)} archivos guardados en '{_rel_path(BASE_DIR / 'outputs', BASE_DIR)}/'")
    print("=" * 68 + "\n")


def main() -> None:
    args = parse_args()
    device_id = (args.device or DEFAULT_DEVICE).strip().lower()
    mode = (args.mode or DEFAULT_MODE).strip().lower()

    print(f"[1/4] Iniciando laboratorio -> device='{device_id}', mode='{mode}'")

    registry = AdapterRegistry()
    rule_path = resolve_rule_file(BASE_DIR, mode=mode)
    if not rule_path.exists():
        raise FileNotFoundError(f"No se encontró el archivo de reglas/catálogo: {rule_path}")

    rule_provider = JsonRuleProvider(rule_path)
    output_sink = FilesystemOutputSink(BASE_DIR / "outputs")
    simulated = False

    try:
        bundle = registry.build_bundle(device_id)
        vendor = str(getattr(bundle, "vendor", "") or "")
        conf_path = resolve_device_root_file(BASE_DIR, device_id=device_id, vendor=vendor)
        schema_path = Path(bundle.schema_path) if bundle.schema_path else None

        print(f"[2/4] Adaptador encontrado -> vendor='{vendor}', platform='{bundle.platform_id}'")
        print(f"[3/4] Archivo seleccionado -> '{_rel_path(conf_path, BASE_DIR)}'")
        print(f"      Reglas cargadas      -> '{_rel_path(rule_path, BASE_DIR)}'")

        schema_provider: SchemaProviderPort = (
            JsonSchemaProvider(schema_path)
            if schema_path and schema_path.exists()
            else EmptySchemaProvider()
        )

        use_case = RunAuditUseCase(
            config_source=FileConfigSource(conf_path),
            config_parser=bundle.parser,
            scope_resolver=bundle.scope_resolver,
            schema_provider=schema_provider,
            rule_provider=rule_provider,
            output_sink=output_sink,
            item_formatter=bundle.cli_formatter,
            entity_synthesizer=bundle.entity_synthesizer,
        )
    except KeyError:
        simulated = True
        conf_path = resolve_device_root_file(BASE_DIR, device_id=device_id, vendor="")
        print(f"[2/4] Sin integración nativa para '{device_id}' -> usando adaptador simulado")
        print(f"[3/4] Archivo seleccionado -> '{_rel_path(conf_path, BASE_DIR)}'")
        print(f"      Reglas cargadas      -> '{_rel_path(rule_path, BASE_DIR)}'")

        use_case = RunAuditUseCase(
            config_source=FileConfigSource(conf_path),
            config_parser=SimulatedConfigParser(device_id=device_id),
            scope_resolver=SimulatedScopeResolver(device_id=device_id, vendor="simulated"),
            schema_provider=EmptySchemaProvider(),
            rule_provider=rule_provider,
            output_sink=output_sink,
            item_formatter=_simulated_item_formatter,
            entity_synthesizer=None,
        )

    print("[4/4] Ejecutando motor de auditoría determinista...")
    result = use_case.execute()
    print_execution_summary(
        result=result,
        conf_path=conf_path,
        rule_path=rule_path,
        mode=mode,
        simulated=simulated,
    )


if __name__ == "__main__":
    main()
