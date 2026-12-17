"""Code intelligence: Tree-sitter / Python AST parsing, static analysis, and semantic chunking."""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional

import tree_sitter_javascript as tsjs
import tree_sitter_python as tspython
import tree_sitter_typescript as tsts
from tree_sitter import Language, Node, Parser

PY_LANG = Language(tspython.language())
JS_LANG = Language(tsjs.language())
TS_LANG = Language(tsts.language_typescript())
TSX_LANG = Language(tsts.language_tsx())

EXT_TO_LANGUAGE: Dict[str, str] = {
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".json": "json",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".md": "markdown",
    ".sql": "sql",
    ".sh": "bash",
    ".bash": "bash",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".cs": "csharp",
    ".cpp": "cpp",
    ".c": "c",
    ".h": "c",
    ".css": "css",
    ".scss": "scss",
    ".html": "html",
    ".toml": "toml",
    ".xml": "xml",
}


@dataclass
class ParsedSymbol:
    name: str
    kind: str  # function | async_function | class | method | interface
    start_line: int
    end_line: int
    signature: str = ""
    docstring: str = ""
    complexity: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "signature": self.signature,
            "docstring": self.docstring,
            "complexity": self.complexity,
        }


@dataclass
class CodeChunkData:
    file_path: str
    symbol_name: str
    chunk_type: str
    language: str
    start_line: int
    end_line: int
    content: str
    token_count: int
    chunk_hash: str


@dataclass
class StaticFinding:
    severity: str
    category: str
    title: str
    description: str
    file_path: str
    start_line: int
    end_line: int
    evidence: str
    suggested_fix: str
    source: str = "static_analysis"


@dataclass
class ParsedFileResult:
    language: str
    symbols: List[ParsedSymbol] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    chunks: List[CodeChunkData] = field(default_factory=list)


def detect_language(file_path: str) -> str:
    lower = file_path.lower()
    if PurePosixPath(lower).name == "dockerfile":
        return "dockerfile"
    suffix = PurePosixPath(lower).suffix
    return EXT_TO_LANGUAGE.get(suffix, "text")


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:32]


def _extract_python_ast(content: str) -> tuple[List[ParsedSymbol], List[str]]:
    symbols: List[ParsedSymbol] = []
    imports: List[str] = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return symbols, imports

    lines = content.splitlines()

    def _complexity(node: ast.AST) -> int:
        score = 1
        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.With, ast.IfExp)):
                score += 1
            elif isinstance(child, ast.BoolOp):
                score += max(1, len(child.values) - 1)
        return score

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)

    def _visit_body(body: List[ast.stmt], class_prefix: str = "") -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                sig_line = lines[stmt.lineno - 1].strip() if stmt.lineno - 1 < len(lines) else f"class {stmt.name}"
                symbols.append(
                    ParsedSymbol(
                        name=stmt.name,
                        kind="class",
                        start_line=stmt.lineno,
                        end_line=stmt.end_lineno or stmt.lineno,
                        signature=sig_line[:200],
                        docstring=(ast.get_docstring(stmt) or "")[:400],
                        complexity=_complexity(stmt),
                    )
                )
                _visit_body(stmt.body, class_prefix=f"{stmt.name}.")
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if class_prefix else ("async_function" if isinstance(stmt, ast.AsyncFunctionDef) else "function")
                args = [a.arg for a in stmt.args.args]
                sig = f"{'async ' if isinstance(stmt, ast.AsyncFunctionDef) else ''}def {class_prefix}{stmt.name}({', '.join(args)})"
                symbols.append(
                    ParsedSymbol(
                        name=f"{class_prefix}{stmt.name}",
                        kind=kind,
                        start_line=stmt.lineno,
                        end_line=stmt.end_lineno or stmt.lineno,
                        signature=sig[:200],
                        docstring=(ast.get_docstring(stmt) or "")[:400],
                        complexity=_complexity(stmt),
                    )
                )

    _visit_body(tree.body)
    return symbols, sorted(set(imports))


def _extract_treesitter_symbols(content: str, language: str) -> tuple[List[ParsedSymbol], List[str]]:
    lang_map = {
        "python": PY_LANG,
        "javascript": JS_LANG,
        "typescript": TS_LANG,
        "tsx": TSX_LANG,
    }
    ts_lang = lang_map.get(language)
    if ts_lang is None:
        return [], []

    parser = Parser(ts_lang)
    source_bytes = content.encode("utf-8", errors="replace")
    tree = parser.parse(source_bytes)
    symbols: List[ParsedSymbol] = []
    imports: List[str] = []

    def node_text(n: Optional[Node]) -> str:
        if n is None:
            return ""
        return source_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def walk(node: Node, class_name: str = "") -> None:
        ntype = node.type
        if ntype in ("import_statement", "import_from_statement"):
            txt = node_text(node)
            m = re.search(r"""['"]([^'"]+)['"]""", txt)
            if m:
                imports.append(m.group(1))
        elif ntype == "class_declaration":
            name_node = node.child_by_field_name("name")
            cname = node_text(name_node) or "AnonymousClass"
            symbols.append(
                ParsedSymbol(
                    name=cname,
                    kind="class",
                    start_line=node.start_point.row + 1,
                    end_line=node.end_point.row + 1,
                    signature=node_text(node).splitlines()[0][:200],
                )
            )
            for child in node.children:
                walk(child, class_name=cname)
            return
        elif ntype in ("function_declaration", "method_definition", "interface_declaration"):
            name_node = node.child_by_field_name("name")
            fname = node_text(name_node) or "anonymous"
            full_name = f"{class_name}.{fname}" if class_name and ntype == "method_definition" else fname
            kind = (
                "interface"
                if ntype == "interface_declaration"
                else ("method" if class_name and ntype == "method_definition" else "function")
            )
            symbols.append(
                ParsedSymbol(
                    name=full_name,
                    kind=kind,
                    start_line=node.start_point.row + 1,
                    end_line=node.end_point.row + 1,
                    signature=node_text(node).splitlines()[0][:200],
                )
            )
        elif ntype == "lexical_declaration":
            for child in node.children:
                if child.type == "variable_declarator":
                    name_node = child.child_by_field_name("name")
                    val_node = child.child_by_field_name("value")
                    if val_node is not None and val_node.type in ("arrow_function", "function_expression"):
                        fname = node_text(name_node)
                        if fname:
                            symbols.append(
                                ParsedSymbol(
                                    name=fname,
                                    kind="function",
                                    start_line=node.start_point.row + 1,
                                    end_line=node.end_point.row + 1,
                                    signature=node_text(node).splitlines()[0][:200],
                                )
                            )
        for child in node.children:
            walk(child, class_name=class_name)

    walk(tree.root_node)
    return symbols, sorted(set(imports))


def chunk_source_file(
    file_path: str,
    content: str,
    language: str,
    symbols: List[ParsedSymbol],
    max_lines_per_chunk: int = 80,
) -> List[CodeChunkData]:
    """Produce semantic AST-aligned chunks with line-window fallback."""
    lines = content.splitlines()
    if not lines:
        return []

    chunks: List[CodeChunkData] = []
    covered_ranges: List[tuple[int, int]] = []

    # Sort top-level / non-overlapping meaningful symbols
    ordered = sorted(
        [s for s in symbols if s.kind in ("function", "async_function", "method", "class", "interface")],
        key=lambda s: (s.start_line, -(s.end_line - s.start_line)),
    )

    for sym in ordered:
        # Skip whole class if it is huge and has methods extracted separately
        span = sym.end_line - sym.start_line + 1
        if sym.kind == "class" and span > max_lines_per_chunk:
            continue
        start = max(1, sym.start_line)
        end = min(len(lines), sym.end_line)
        if end < start:
            continue
        slice_lines = lines[start - 1 : end]
        # Sub-split very large functions
        if len(slice_lines) > max_lines_per_chunk:
            for offset in range(0, len(slice_lines), max_lines_per_chunk - 10):
                sub = slice_lines[offset : offset + max_lines_per_chunk]
                sub_start = start + offset
                sub_end = sub_start + len(sub) - 1
                text = "\n".join(sub)
                chunks.append(
                    CodeChunkData(
                        file_path=file_path,
                        symbol_name=sym.name,
                        chunk_type=sym.kind,
                        language=language,
                        start_line=sub_start,
                        end_line=sub_end,
                        content=text,
                        token_count=_estimate_tokens(text),
                        chunk_hash=_hash_text(f"{file_path}:{sub_start}:{text}"),
                    )
                )
        else:
            text = "\n".join(slice_lines)
            chunks.append(
                CodeChunkData(
                    file_path=file_path,
                    symbol_name=sym.name,
                    chunk_type=sym.kind,
                    language=language,
                    start_line=start,
                    end_line=end,
                    content=text,
                    token_count=_estimate_tokens(text),
                    chunk_hash=_hash_text(f"{file_path}:{start}:{text}"),
                )
            )
        covered_ranges.append((start, end))

    # Add header / module-level chunks or fallback window chunks for uncovered lines
    if not chunks:
        step = max_lines_per_chunk - 10
        for idx in range(0, len(lines), step):
            sub = lines[idx : idx + max_lines_per_chunk]
            start_l = idx + 1
            end_l = start_l + len(sub) - 1
            text = "\n".join(sub)
            chunks.append(
                CodeChunkData(
                    file_path=file_path,
                    symbol_name=PurePosixPath(file_path).name,
                    chunk_type="module_window",
                    language=language,
                    start_line=start_l,
                    end_line=end_l,
                    content=text,
                    token_count=_estimate_tokens(text),
                    chunk_hash=_hash_text(f"{file_path}:{start_l}:{text}"),
                )
            )
            if end_l >= len(lines):
                break
    else:
        # Include top imports/module header if first symbol starts after line 1
        first_sym_line = min(s for s, _ in covered_ranges)
        if first_sym_line > 3:
            header_end = min(first_sym_line - 1, 50)
            header_text = "\n".join(lines[:header_end])
            if header_text.strip():
                chunks.insert(
                    0,
                    CodeChunkData(
                        file_path=file_path,
                        symbol_name="module_header",
                        chunk_type="module_header",
                        language=language,
                        start_line=1,
                        end_line=header_end,
                        content=header_text,
                        token_count=_estimate_tokens(header_text),
                        chunk_hash=_hash_text(f"{file_path}:1:{header_text}"),
                    ),
                )

    return chunks


def parse_source_file(file_path: str, content: str) -> ParsedFileResult:
    """Parse a source file using Python AST + Tree-sitter and generate chunks."""
    language = detect_language(file_path)
    symbols: List[ParsedSymbol] = []
    imports: List[str] = []

    if language == "python":
        symbols, imports = _extract_python_ast(content)
        if not symbols:
            symbols, ts_imports = _extract_treesitter_symbols(content, "python")
            imports = sorted(set(imports + ts_imports))
    elif language in ("javascript", "typescript", "tsx"):
        symbols, imports = _extract_treesitter_symbols(content, language)

    chunks = chunk_source_file(file_path, content, language, symbols)
    return ParsedFileResult(language=language, symbols=symbols, imports=imports, chunks=chunks)


def run_static_analysis(files: List[Dict[str, Any]]) -> List[StaticFinding]:
    """Deterministic AST and pattern static analysis (strictly separated from AI findings)."""
    findings: List[StaticFinding] = []
    seen_body_hashes: Dict[str, tuple[str, str, int]] = {}

    security_rules = [
        (
            re.compile(r"\beval\s*\("),
            "High",
            "security",
            "Use of dynamic eval()",
            "Calling eval() on untrusted input allows arbitrary code execution.",
            "Replace eval() with ast.literal_eval() for literals or explicit JSON/schema parsing.",
        ),
        (
            re.compile(r"\bexec\s*\("),
            "High",
            "security",
            "Use of dynamic exec()",
            "exec() executes arbitrary dynamically constructed code strings.",
            "Refactor to use safe dispatch maps or explicit functions instead of exec().",
        ),
        (
            re.compile(r"\bsubprocess\.(?:run|Popen|call)\([^)]*shell\s*=\s*True"),
            "High",
            "security",
            "Subprocess invoked with shell=True",
            "Using shell=True with dynamic arguments risks OS command injection.",
            "Pass command arguments as a list and set shell=False.",
        ),
        (
            re.compile(r"\bpickle\.loads?\s*\("),
            "High",
            "security",
            "Unsafe pickle deserialization",
            "Deserializing untrusted pickle data can execute arbitrary code during unpickling.",
            "Use JSON or MessagePack for untrusted payloads.",
        ),
        (
            re.compile(r"\byaml\.load\s*\([^)]*\)"),
            "Medium",
            "security",
            "Potentially unsafe yaml.load()",
            "yaml.load() without SafeLoader can instantiate arbitrary Python objects.",
            "Use yaml.safe_load() instead of yaml.load().",
        ),
        (
            re.compile(r"dangerouslySetInnerHTML"),
            "High",
            "security",
            "React dangerouslySetInnerHTML usage",
            "Injecting raw HTML risks Cross-Site Scripting (XSS) if content is not sanitized.",
            "Sanitize HTML with DOMPurify or render structured React elements.",
        ),
    ]

    for f in files:
        path = f["path"]
        content = f.get("content", "")
        lang = f.get("language", detect_language(path))
        lines = content.splitlines()

        # Regex security & pattern scan (skip test files for certain noisy checks)
        is_test_file = "test" in path.lower()
        for line_idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "//")):
                continue
            for pattern, sev, cat, title, desc, fix in security_rules:
                if "yaml.load" in title and "SafeLoader" in line:
                    continue
                if pattern.search(line):
                    findings.append(
                        StaticFinding(
                            severity=sev,
                            category=cat,
                            title=title,
                            description=desc,
                            file_path=path,
                            start_line=line_idx,
                            end_line=line_idx,
                            evidence=stripped[:240],
                            suggested_fix=fix,
                        )
                    )

            # SQL string formatting check
            if re.search(r"""\.execute\s*\(\s*f['"]""", line):
                findings.append(
                    StaticFinding(
                        severity="Critical",
                        category="security",
                        title="Potential SQL injection via f-string in execute()",
                        description="Interpolating variables directly into SQL query strings risks SQL injection.",
                        file_path=path,
                        start_line=line_idx,
                        end_line=line_idx,
                        evidence=stripped[:240],
                        suggested_fix="Use parameterized queries / bound placeholders.",
                    )
                )

            if lang == "python" and re.match(r"^except\s*:\s*$", stripped):
                findings.append(
                    StaticFinding(
                        severity="Medium",
                        category="reliability",
                        title="Bare except clause catches SystemExit/KeyboardInterrupt",
                        description="Catching all exceptions indiscriminately masks bugs and interrupts shutdown signals.",
                        file_path=path,
                        start_line=line_idx,
                        end_line=line_idx,
                        evidence=stripped,
                        suggested_fix="Catch specific exception types (e.g., except ValueError as exc:).",
                    )
                )

        # Python AST quality checks (mutable defaults, complexity, long functions, duplicate bodies)
        if lang == "python" and not is_test_file:
            try:
                tree = ast.parse(content)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        # Mutable default arguments
                        for default in list(node.args.defaults) + [
                            d for d in node.args.kw_defaults if d is not None
                        ]:
                            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                                findings.append(
                                    StaticFinding(
                                        severity="High",
                                        category="bug_risk",
                                        title=f"Mutable default argument in '{node.name}'",
                                        description=(
                                            "Mutable default arguments (list/dict/set) are shared across calls "
                                            "and cause subtle state-leakage bugs."
                                        ),
                                        file_path=path,
                                        start_line=node.lineno,
                                        end_line=node.lineno,
                                        evidence=lines[node.lineno - 1].strip()[:240]
                                        if node.lineno - 1 < len(lines)
                                        else node.name,
                                        suggested_fix="Default to None and initialize inside the function body.",
                                    )
                                )
                        span = (node.end_lineno or node.lineno) - node.lineno + 1
                        if span > 75:
                            findings.append(
                                StaticFinding(
                                    severity="Low",
                                    category="maintainability",
                                    title=f"Long function '{node.name}' ({span} lines)",
                                    description="Functions exceeding 75 lines reduce readability and testability.",
                                    file_path=path,
                                    start_line=node.lineno,
                                    end_line=node.end_lineno or node.lineno,
                                    evidence=f"def {node.name} spans lines {node.lineno}-{node.end_lineno}",
                                    suggested_fix="Extract cohesive sub-steps into smaller helper functions.",
                                )
                            )
                        # Duplicate function body check
                        if span >= 8:
                            norm_body = re.sub(
                                r"\s+",
                                " ",
                                "\n".join(lines[node.lineno : (node.end_lineno or node.lineno)]),
                            ).strip()
                            if len(norm_body) > 120:
                                bhash = _hash_text(norm_body)
                                if bhash in seen_body_hashes:
                                    orig_path, orig_name, orig_line = seen_body_hashes[bhash]
                                    findings.append(
                                        StaticFinding(
                                            severity="Low",
                                            category="duplication",
                                            title=f"Duplicate logic detected in '{node.name}'",
                                            description=(
                                                f"Function body closely matches '{orig_name}' in "
                                                f"{orig_path}:{orig_line}."
                                            ),
                                            file_path=path,
                                            start_line=node.lineno,
                                            end_line=node.end_lineno or node.lineno,
                                            evidence=f"Matches {orig_path}:{orig_line}",
                                            suggested_fix="Consolidate shared logic into a reusable helper.",
                                        )
                                    )
                                else:
                                    seen_body_hashes[bhash] = (path, node.name, node.lineno)
            except SyntaxError:
                findings.append(
                    StaticFinding(
                        severity="Medium",
                        category="bug_risk",
                        title="Python syntax error detected by AST parser",
                        description="File could not be parsed cleanly as Python syntax.",
                        file_path=path,
                        start_line=1,
                        end_line=1,
                        evidence=path,
                        suggested_fix="Fix the syntax error before deploying or running tests.",
                    )
                )

    return findings
