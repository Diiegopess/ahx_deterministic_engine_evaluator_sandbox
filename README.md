## Arquitectura Hexagonal

La estructura separa el núcleo compartido de las implementaciones específicas de cada *vendor* y dispositivo:

* **`src/domain/` (Núcleo del dominio):** Modelos de datos (`DeviceContext`, `ScopeContext`, `NetworkInterface`, `ItemEvaluation`), extractor declarativo basado en esquemas, operadores deterministas, motor de resolución de reglas, métricas y renderizado de plantillas.

* **`src/ports/` (Contratos):** Interfaces que definen qué necesita el núcleo (`ConfigParserPort`, `ScopeResolverPort`, `EntitySynthesizerPort`, `ConfigSourcePort`, `SchemaProviderPort`, `RuleProviderPort`, `AuditOutputSinkPort`).

* **`src/application/` (Casos de uso):** Orquestación del flujo completo de auditoría (`RunAuditUseCase`) sin acoplarse a ningún dispositivo concreto.

* **`src/infrastructure/` (Adaptadores y datos):**

  * **`shared/`:** Lectura de archivos de configuración, carga de esquemas/reglas JSON, formateo de vistas previas y escritura de salidas.

  * **`adapter_registry.py`:** Registro central (`AdapterRegistry`) que resuelve e instancia el `PlatformBundle` correspondiente a cada dispositivo.

  * **`<vendor>/<dispositivo>/`:** Adaptadores, perfiles de capacidades, esquemas de entidades (`data/*.json`) y formateadores CLI propios de cada plataforma.

---

## Estructura de Directorios

```text
AHx_deterministic_engine_evaluator_sandbox/
├── conf_input/                     # Configuraciones locales por vendor/dispositivo (ignoradas en Git)
│   ├── cisco/
│   │   └── ios/
│   ├── fortinet/
│   │   ├── fac/
│   │   ├── faz/
│   │   └── fortigate/
│   └── paloalto/
│       └── panos/
├── data/
│   └── benchmarks/                 # Catálogos y reglas de evaluación
│       ├── rule_catalog_input.json
│       ├── rule_input.json
│       ├── cisco/
│       ├── fortinet/
│       └── paloalto/
├── outputs/                        # Artefactos generados por run_lab.py (ignorados en Git)
├── src/
│   ├── application/
│   │   └── run_audit_use_case.py
│   ├── domain/
│   │   ├── extractor.py
│   │   ├── metrics.py
│   │   ├── models.py
│   │   ├── operators.py
│   │   ├── rule_resolver.py
│   │   └── template_renderer.py
│   ├── infrastructure/
│   │   ├── cisco/
│   │   ├── fortinet/
│   │   │   ├── fac/
│   │   │   ├── faz/
│   │   │   └── fortigate/          # Implementación activa (FortiGate / FortiOS)
│   │   │       ├── data/
│   │   │       │   └── fortigate_entity_sections.json
│   │   │       ├── profiles/
│   │   │       │   └── fortigate_model_profile.py
│   │   │       ├── __init__.py
│   │   │       ├── fortigate_cli_formatter.py
│   │   │       ├── fortigate_conf_parser.py
│   │   │       ├── fortigate_integration.py
│   │   │       ├── fortigate_scope_resolver.py
│   │   │       └── synthetic_extractor.py
│   │   ├── paloalto/
│   │   ├── shared/
│   │   │   ├── file_config_source.py
│   │   │   ├── file_system_output_sink.py
│   │   │   ├── json_rule_provider.py
│   │   │   ├── json_schema_provider.py
│   │   │   └── preview_formatter.py
│   │   └── adapter_registry.py
│   └── ports/
│       ├── audit_output_sink.py
│       ├── config_parser.py
│       ├── config_source.py
│       ├── entity_synthesizer.py
│       ├── rule_provider.py
│       ├── schema_provider.py
│       └── scope_resolver.py
├── .gitignore
├── generar_estructura.py
├── README.md
├── requirements.txt
└── run_lab.py
```

---

## Estado Actual de Implementación

* **Implementado y operativo:**

  * Núcleo determinista completo (`domain`, `application`, `ports`, `infrastructure/shared` y `AdapterRegistry`).

  * Integración completa para **Fortinet FortiGate (FortiOS)** (`src/infrastructure/fortinet/fortigate/`), con parser, resolución de ámbitos (`global` y VDOMs), topología de interfaces/zonas/SD-WAN, perfil por modelo (`FortiGateModelProfile`), esquema declarativo (`fortigate_entity_sections.json`) y síntesis de entidades derivadas.

  * `run_lab.py` genérico con soporte para ejecución sin parámetros (por defecto `fortigate` + `catalogo`), selección de `--mode` (`rule` / `catalogo`) y `--device`, y fallback simulado si un dispositivo aún no tiene integración nativa.

* **Estructura de referencia / simulación:**

  * Los directorios de `fortinet/faz`, `fortinet/fac`, `paloalto/panos` y `cisco/ios` conservan la taxonomía prevista como referencia arquitectónica.

---

## Ejecución del Laboratorio

1. **Ejecución por defecto (sin parámetros):**

   Toma el archivo ubicado en la raíz de la carpeta del dispositivo `fortigate` (`conf_input/fortinet/fortigate/`) y el catálogo `data/benchmarks/rule_catalog_input.json`:

   ```bash
   python run_lab.py
   ```
