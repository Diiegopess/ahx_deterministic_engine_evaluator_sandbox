from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import fnmatch
from pathlib import Path


AUTHOR_SIGNATURE = "Diegopess"

DEFAULT_EXCLUDED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "env",
    ".idea",
    ".vscode",
}

DEFAULT_EXCLUDED_FILES = {
    ".DS_Store",
    "Thumbs.db",
    "estructura_proyecto.txt",
}


def build_header(project_name: str, rules_count: int) -> str:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    return (
        f"Proyecto   : {project_name}\n"
        f"Autor      : {AUTHOR_SIGNATURE}\n"
        f"Generado   : {timestamp} (reglas .gitignore aplicadas: {rules_count})\n"
        f"{'-' * 64}\n\n"
    )


@dataclass(frozen=True)
class GitignoreRule:
    pattern: str
    negated: bool
    dir_only: bool
    anchored: bool
    has_slash: bool


def parse_gitignore(gitignore_path: Path) -> list[GitignoreRule]:
    """Lee un archivo .gitignore y convierte sus líneas útiles en reglas."""
    if not gitignore_path.exists() or not gitignore_path.is_file():
        return []

    rules: list[GitignoreRule] = []
    raw_lines = gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines()

    for raw_line in raw_lines:
        line = raw_line.rstrip("\r\n")
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        negated = False
        if stripped.startswith("!"):
            negated = True
            stripped = stripped[1:].lstrip()
            if not stripped:
                continue

        dir_only = stripped.endswith("/")
        if dir_only:
            stripped = stripped.rstrip("/")
            if not stripped:
                continue

        anchored = stripped.startswith("/")
        if anchored:
            stripped = stripped.lstrip("/")

        has_slash = "/" in stripped
        rules.append(
            GitignoreRule(
                pattern=stripped,
                negated=negated,
                dir_only=dir_only,
                anchored=anchored,
                has_slash=has_slash,
            )
        )

    return rules


def _match_rule(rel_posix: str, name: str, is_dir: bool, rule: GitignoreRule) -> bool:
    """Evalúa si una ruta relativa coincide con una regla de .gitignore."""
    if rule.dir_only and not is_dir:
        return False

    if not rule.has_slash and not rule.anchored:
        return fnmatch.fnmatchcase(name, rule.pattern)

    pat = rule.pattern
    if pat.startswith("**/"):
        sub_pat = pat[3:]
        if fnmatch.fnmatchcase(rel_posix, sub_pat):
            return True
        parts = rel_posix.split("/")
        for i in range(len(parts)):
            candidate = "/".join(parts[i:])
            if fnmatch.fnmatchcase(candidate, sub_pat):
                return True
        return False

    if fnmatch.fnmatchcase(rel_posix, pat):
        return True
    if is_dir and rel_posix.startswith(pat.rstrip("*") + "/"):
        return True

    return False


def is_ignored_by_gitignore(
    rel_path: Path,
    is_dir: bool,
    rules: list[GitignoreRule],
) -> bool:
    """Determina si una ruta está ignorada aplicando las reglas de .gitignore en orden."""
    rel_posix = rel_path.as_posix()
    name = rel_path.name
    ignored = False

    for rule in rules:
        if _match_rule(rel_posix, name, is_dir, rule):
            ignored = not rule.negated

    return ignored


def collect_clean_entries(
    root_dir: Path,
    rules: list[GitignoreRule],
    include_empty_dirs: bool = False,
) -> list[tuple[Path, bool]]:
    """Recorre el proyecto leyendo .gitignore y devuelve (ruta_relativa, es_directorio)."""
    collected: list[tuple[Path, bool]] = []

    def walk(current_dir: Path) -> None:
        try:
            entries = sorted(current_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except PermissionError:
            return

        for entry in entries:
            rel = entry.relative_to(root_dir)
            is_dir = entry.is_dir()

            if is_dir and entry.name in DEFAULT_EXCLUDED_DIRS:
                continue
            if not is_dir and entry.name in DEFAULT_EXCLUDED_FILES:
                continue

            if is_dir and is_ignored_by_gitignore(rel, True, rules):
                has_negation_inside = any(
                    r.negated and (rel.as_posix() + "/").startswith(r.pattern.split("*")[0])
                    for r in rules
                )
                if not has_negation_inside:
                    continue

            if not is_dir and is_ignored_by_gitignore(rel, False, rules):
                continue

            if is_dir:
                before_len = len(collected)
                walk(entry)
                has_children = len(collected) > before_len
                if not has_children and include_empty_dirs:
                    collected.append((rel, True))
            else:
                collected.append((rel, False))

    walk(root_dir)
    return collected


def build_tree_lines(root_name: str, entries: list[tuple[Path, bool]]) -> list[str]:
    """Construye las líneas visuales del árbol a partir de (ruta_relativa, es_directorio)."""
    FILE_MARKER = object()
    tree: dict[str, dict | object] = {}

    for rel, is_dir_leaf in entries:
        if not rel.parts:
            continue
        node = tree
        for idx, part in enumerate(rel.parts):
            is_last = idx == len(rel.parts) - 1
            if is_last and not is_dir_leaf:
                if part not in node:
                    node[part] = FILE_MARKER
            else:
                if not isinstance(node.get(part), dict):
                    node[part] = {}
                node = node[part]  # type: ignore[assignment]

    def render(node: dict[str, dict | object], prefix: str = "") -> list[str]:
        lines: list[str] = []
        items = sorted(node.items(), key=lambda kv: (kv[1] is FILE_MARKER, kv[0].lower()))
        total = len(items)
        for idx, (name, child) in enumerate(items):
            is_last = idx == total - 1
            connector = "└── " if is_last else "├── "
            is_dir = isinstance(child, dict)
            lines.append(f"{prefix}{connector}{name}{'/' if is_dir else ''}")
            if is_dir:
                ext = "    " if is_last else "│   "
                lines.extend(render(child, prefix + ext))  # type: ignore[arg-type]
        return lines

    return [f"{root_name}/"] + render(tree)


def export_directory_tree(
    target_dir: Path,
    output_filename: str = "estructura_proyecto.txt",
    include_empty_dirs: bool = False,
) -> None:
    resolved_dir = target_dir.resolve()
    if not resolved_dir.exists() or not resolved_dir.is_dir():
        print(f"Aviso: '{resolved_dir}' no es un directorio válido.")
        return

    gitignore_file = resolved_dir / ".gitignore"
    rules = parse_gitignore(gitignore_file)
    entries = collect_clean_entries(
        root_dir=resolved_dir,
        rules=rules,
        include_empty_dirs=include_empty_dirs,
    )
    lines = build_tree_lines(resolved_dir.name, entries)
    header = build_header(project_name=resolved_dir.name, rules_count=len(rules))

    output_path = resolved_dir / output_filename
    output_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"Árbol generado en '{output_path}' (proyecto: '{resolved_dir.name}', reglas: {len(rules)})")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Genera el árbol del proyecto leyendo .gitignore."
    )
    parser.add_argument(
        "target_dir",
        nargs="?",
        default=".",
        help="Directorio del proyecto (por defecto: directorio actual).",
    )
    parser.add_argument(
        "--include-empty",
        action="store_true",
        help="Incluye carpetas vacías visibles.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    export_directory_tree(
        target_dir=Path(args.target_dir),
        include_empty_dirs=args.include_empty,
    )


if __name__ == "__main__":
    main()
