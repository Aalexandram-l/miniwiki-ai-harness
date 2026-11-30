"""Поиск потенциально опасных конструкций в Python-коде проекта."""

from __future__ import annotations

import argparse
import ast
from pathlib import Path

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
}


def get_call_name(node: ast.Call) -> str:
    """Возвращает имя вызываемой функции."""
    func = node.func

    if isinstance(func, ast.Name):
        return func.id

    if isinstance(func, ast.Attribute):
        return func.attr

    return ""


class SecurityVisitor(ast.NodeVisitor):
    """Ищет распространённые потенциально опасные конструкции."""

    def __init__(self) -> None:
        self.findings: list[tuple[int, str]] = []

    def visit_Call(self, node: ast.Call) -> None:
        name = get_call_name(node)

        if name in {"eval", "exec"}:
            self.findings.append((node.lineno, f"Использование {name}()"))

        elif name == "loads" and isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name):
                if node.func.value.id == "pickle":
                    self.findings.append(
                        (node.lineno, "Десериализация через pickle.loads()")
                    )

        elif name in {"execute", "executemany"} and node.args:
            if isinstance(node.args[0], ast.JoinedStr):
                self.findings.append(
                    (node.lineno, "SQL-запрос с использованием f-строки")
                )

        elif name == "mark_safe":
            self.findings.append((node.lineno, "Использование mark_safe() для HTML"))

        elif name == "load" and isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name):
                if node.func.value.id == "yaml":
                    has_safe_loader = any(
                        keyword.arg == "Loader"
                        and isinstance(keyword.value, ast.Attribute)
                        and keyword.value.attr == "SafeLoader"
                        for keyword in node.keywords
                    )
                    if not has_safe_loader:
                        self.findings.append(
                            (node.lineno, "yaml.load() без явного SafeLoader")
                        )

        if any(
            keyword.arg == "shell"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in node.keywords
        ):
            self.findings.append((node.lineno, "Вызов процесса с shell=True"))

        if any(
            keyword.arg == "verify"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is False
            for keyword in node.keywords
        ):
            self.findings.append(
                (node.lineno, "Отключена проверка TLS через verify=False")
            )

        self.generic_visit(node)


def scan_file(path: Path) -> list[tuple[int, str]]:
    """Проверяет один Python-файл."""
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (OSError, UnicodeError, SyntaxError) as error:
        print(f"[ERROR] {path}: {error}")
        return []

    visitor = SecurityVisitor()
    visitor.visit(tree)
    return visitor.findings


def find_python_files(root: Path) -> list[Path]:
    """Находит Python-файлы, исключая служебные директории."""
    return sorted(
        path
        for path in root.rglob("*.py")
        if not any(part in EXCLUDED_DIRS for part in path.parts)
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Поиск потенциально опасных конструкций в Python-коде."
    )
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Файл или директория для проверки (по умолчанию: текущая папка).",
    )
    args = parser.parse_args()

    root = args.path.resolve()

    if not root.exists():
        print(f"[ERROR] Путь не существует: {root}")
        return 2

    files = [root] if root.is_file() else find_python_files(root)

    files = [path for path in files if path.suffix == ".py"]

    if not files:
        print("Python-файлы для проверки не найдены.")
        return 0

    total_findings = 0

    for path in files:
        findings = scan_file(path)

        for line, message in findings:
            print(f"[WARNING] {path}:{line} — {message}")
            total_findings += 1

    print()
    print(f"Проверено файлов: {len(files)}")
    print(f"Потенциальных проблем: {total_findings}")
    print("Все предупреждения требуют ручной проверки.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
