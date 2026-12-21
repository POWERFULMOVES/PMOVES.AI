#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""fork_overlay_gate -- does the PMOVES overlay still resolve against the new upstream?

WHY THIS EXISTS
---------------
On 2026-12-21 the wger fork sync (POWERFULMOVES/Pmoves-Health-wger PR #9)
produced a merge that BUILT clean and could not BOOT. The fork-only file
`wger/observability/signals.py` imported `WeightEntry` from
`wger.weight.models`, a module upstream had deleted in the sync range, and
read `WorkoutSession.date/time_start/time_end`, fields upstream had renamed.

Nothing in the fleet could see it:

* the fleet-fork-sync skill checks git state only (2-parent merge, gitlink
  fast-forward);
* `agent-zero-upstream-check.yml` measures the conflict surface as the
  INTERSECTION of files the overlay touched and files upstream changed.
  Upstream never touched `signals.py`. It deleted the module `signals.py`
  imports. An intersection of changed files cannot see a dependency edge.

This tool measures the dependency edge instead. It is git + `ast` only: no
Django, no import of the code under test, no network.

WHAT IT DOES
------------
1. Overlay surface: files added or modified in
   ``merge-base(upstream, hardened)..hardened``.
2. Upstream range: ``old-base..new-tip`` (``git diff --name-status -M``) for
   deleted and renamed paths.
3. For each overlay Python file, parse with ``ast`` and collect every import
   (module + imported names, including ``import a.b`` attribute chains and
   relative imports), Django signal receivers (``@receiver(..., sender=X)``,
   ``sig.connect(fn, sender=X)``) and ORM lookups on imported model classes.
4. Report every overlay file:line that references something that existed in
   upstream at old-base and no longer exists in the target tree:
   * ``module-removed``  -- the imported module is gone (renamed hint from -M);
   * ``name-removed``    -- the module survives but no longer binds the name;
   * ``field-removed``   -- a model field/member read on a receiver
     ``instance`` or used in an ORM lookup is gone from the class.

The TARGET tree is what the overlay will run against:
* if new-tip is already an ancestor of hardened (the merge exists), the
  target is ``hardened`` itself;
* otherwise it is new-tip with the overlay's files laid on top (for a file
  both sides changed, upstream's new symbols plus the overlay's additions).

EXIT CODES (fleet doctrine)
---------------------------
0  clean        -- every in-repo reference the overlay makes still resolves
1  findings     -- at least one overlay reference points at something removed
3  could-not-measure -- a ref did not resolve, git failed, the range is empty,
   or an overlay file / a module it imports could not be parsed and there were
   no findings. "Could not measure" is never a pass.

Findings outrank could-not-measure (a finding is actionable either way); the
unmeasured items are still listed.

SCOPE LIMITS (disclosed, not implied away)
------------------------------------------
* Python only. Templates, JS, YAML, settings strings (INSTALLED_APPS dotted
  paths) are counted and listed as not analysed.
* Names re-exported through ``from x import *`` or a module ``__getattr__``
  cannot be enumerated; such a name is reported as unmeasured, not absent.
* Field checks cover receiver ``instance`` attributes, ``getattr(instance,
  'f')`` and ORM keyword/positional lookups rooted at an imported class.
  Arbitrary instance flow (a model passed through three functions) is not
  traced. Members are compared against the class body plus same-module bases.

USAGE
-----
    python3 pmoves/tools/fork_overlay_gate.py --repo <fork checkout> \\
        --upstream <new upstream tip ref> --hardened <overlay ref> \\
        [--old-base <ref>] [--json]

``--old-base`` defaults to ``merge-base(hardened, upstream)``. Passing the
PREVIOUS Hardened commit is fine: a ref that is not on upstream's history is
replaced by its merge-base with the new tip (and the substitution is printed).
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_UNMEASURED = 3

ORM_METHODS = frozenset(
    {
        "filter",
        "exclude",
        "get",
        "create",
        "get_or_create",
        "update_or_create",
        "update",
        "order_by",
        "values",
        "values_list",
        "only",
        "defer",
        "select_related",
        "prefetch_related",
        "latest",
        "earliest",
    }
)
SOURCE_ROOTS = ("", "src/")


class Unmeasurable(Exception):
    """The gate could not measure; maps to exit 3."""


# --------------------------------------------------------------------------
# git
# --------------------------------------------------------------------------
class Git:
    def __init__(self, repo: Path):
        self.repo = repo
        self._blob_cache: dict[tuple[str, str], str | None] = {}

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run(
                ["git", "-C", str(self.repo), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Unmeasurable(f"git {' '.join(args)}: {exc}") from exc
        if check and proc.returncode != 0:
            raise Unmeasurable(
                f"git {' '.join(args)} exited {proc.returncode}: {proc.stderr.strip()[:300]}"
            )
        return proc

    def rev(self, ref: str) -> str:
        proc = self.run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
        if proc.returncode != 0 or not proc.stdout.strip():
            raise Unmeasurable(f"ref does not resolve to a commit: {ref!r}")
        return proc.stdout.strip()

    def is_ancestor(self, a: str, b: str) -> bool:
        proc = self.run("merge-base", "--is-ancestor", a, b, check=False)
        if proc.returncode not in (0, 1):
            raise Unmeasurable(f"git merge-base --is-ancestor {a} {b}: {proc.stderr.strip()}")
        return proc.returncode == 0

    def merge_base(self, a: str, b: str) -> str:
        out = self.run("merge-base", a, b).stdout.strip()
        if not out:
            raise Unmeasurable(f"no merge-base between {a} and {b}")
        return out.splitlines()[0]

    def py_paths(self, ref: str) -> set[str]:
        out = self.run("ls-tree", "-r", "--name-only", "-z", ref).stdout
        return {p for p in out.split("\0") if p.endswith(".py")}

    def name_status(self, a: str, b: str, renames: bool) -> list[tuple[str, str, str]]:
        flag = "-M" if renames else "--no-renames"
        out = self.run("diff", "--name-status", "-z", flag, a, b).stdout
        parts = [p for p in out.split("\0") if p != ""]
        rows: list[tuple[str, str, str]] = []
        i = 0
        while i < len(parts):
            status = parts[i]
            if status[:1] in ("R", "C"):
                rows.append((status[:1], parts[i + 1], parts[i + 2]))
                i += 3
            else:
                rows.append((status[:1], parts[i + 1], parts[i + 1]))
                i += 2
        return rows

    def read(self, ref: str, path: str) -> str | None:
        key = (ref, path)
        if key not in self._blob_cache:
            proc = self.run("cat-file", "-p", f"{ref}:{path}", check=False)
            self._blob_cache[key] = proc.stdout if proc.returncode == 0 else None
        return self._blob_cache[key]


# --------------------------------------------------------------------------
# module symbol tables
# --------------------------------------------------------------------------
def module_name_for(path: str) -> list[str]:
    """Dotted module names a .py path can be imported as (one per source root)."""
    names = []
    for root in SOURCE_ROOTS:
        if root and not path.startswith(root):
            continue
        rel = path[len(root):][:-3]
        if rel.endswith("/__init__"):
            rel = rel[: -len("/__init__")]
        parts = rel.split("/")
        if all(p.isidentifier() for p in parts):
            names.append(".".join(parts))
    return names


def module_index(paths: set[str]) -> dict[str, str]:
    idx: dict[str, str] = {}
    for p in sorted(paths):
        for name in module_name_for(p):
            # a package __init__ and a same-named module cannot both import;
            # first wins deterministically (sorted)
            idx.setdefault(name, p)
    return idx


def package_of(path: str) -> list[str]:
    names = module_name_for(path)
    if not names:
        return []
    parts = names[0].split(".")
    return parts if path.endswith("/__init__.py") else parts[:-1]


def resolve_relative(path: str, level: int, module: str | None) -> str | None:
    if level == 0:
        return module
    pkg = package_of(path)
    if level - 1 > len(pkg):
        return None
    base = pkg[: len(pkg) - (level - 1)]
    if module:
        base = base + module.split(".")
    return ".".join(base) if base else None


@dataclass
class Symbols:
    names: set[str] = field(default_factory=set)
    open_ended: bool = False  # star import or module __getattr__: absence unprovable
    reexports: dict[str, tuple[str, str]] = field(default_factory=dict)  # name -> (module, orig)
    classes: dict[str, set[str]] = field(default_factory=dict)  # class -> members
    fields: dict[str, set[str]] = field(default_factory=dict)  # class -> call-assigned attrs
    bases: dict[str, list[str]] = field(default_factory=dict)  # class -> same-module base names


def _collect_toplevel(body: list[ast.stmt], sym: Symbols, path: str) -> None:
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sym.names.add(node.name)
            if node.name == "__getattr__":
                sym.open_ended = True
        elif isinstance(node, ast.ClassDef):
            sym.names.add(node.name)
            members: set[str] = set()
            fields: set[str] = set()
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    members.add(item.name)
                elif isinstance(item, ast.Assign):
                    for tgt in item.targets:
                        if isinstance(tgt, ast.Name):
                            members.add(tgt.id)
                            if isinstance(item.value, ast.Call):
                                fields.add(tgt.id)
                elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    members.add(item.target.id)
                    if isinstance(item.value, ast.Call):
                        fields.add(item.target.id)
            sym.classes[node.name] = members
            sym.fields[node.name] = fields
            sym.bases[node.name] = [b.id for b in node.bases if isinstance(b, ast.Name)]
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                for n in ast.walk(tgt):
                    if isinstance(n, ast.Name):
                        sym.names.add(n.id)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(node.target, ast.Name):
            sym.names.add(node.target.id)
        elif isinstance(node, ast.Import):
            for a in node.names:
                sym.names.add(a.asname or a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            mod = resolve_relative(path, node.level, node.module)
            for a in node.names:
                if a.name == "*":
                    sym.open_ended = True
                    continue
                bound = a.asname or a.name
                sym.names.add(bound)
                if mod:
                    sym.reexports[bound] = (mod, a.name)
        elif isinstance(node, (ast.If, ast.Try)):
            _collect_toplevel(node.body, sym, path)
            _collect_toplevel(node.orelse, sym, path)
            if isinstance(node, ast.Try):
                _collect_toplevel(node.finalbody, sym, path)
                for h in node.handlers:
                    _collect_toplevel(h.body, sym, path)
        elif isinstance(node, ast.With):
            _collect_toplevel(node.body, sym, path)


def symbols_of(source: str, path: str) -> Symbols:
    tree = ast.parse(source, filename=path)
    sym = Symbols()
    _collect_toplevel(tree.body, sym, path)
    return sym


# --------------------------------------------------------------------------
# trees
# --------------------------------------------------------------------------
class Tree:
    """A readable tree of Python files: one ref, or new-tip with an overlay laid on top."""

    def __init__(self, git: Git, ref: str, overlay: dict[str, str] | None = None,
                 old_base: str | None = None):
        self.git = git
        self.ref = ref
        self.overlay = overlay or {}  # path -> hardened ref (pre-merge layering)
        self.old_base = old_base
        self.paths = git.py_paths(ref) | set(self.overlay)
        self.index = module_index(self.paths)
        self._sym: dict[str, Symbols | None] = {}
        self.parse_errors: dict[str, str] = {}

    def symbols(self, module: str) -> Symbols | None:
        """None = module absent. Raises Unmeasurable on a parse failure."""
        if module in self._sym:
            if module in self.parse_errors:
                raise Unmeasurable(self.parse_errors[module])
            return self._sym[module]
        path = self.index.get(module)
        if path is None:
            self._sym[module] = None
            return None
        try:
            sym = self._load(path)
        except (SyntaxError, ValueError) as exc:
            self.parse_errors[module] = f"cannot parse {path} at target: {exc}"
            self._sym[module] = None
            raise Unmeasurable(self.parse_errors[module]) from exc
        self._sym[module] = sym
        return sym

    def _load(self, path: str) -> Symbols:
        if path not in self.overlay:
            src = self.git.read(self.ref, path)
            if src is None:
                raise ValueError(f"blob unreadable at {self.ref[:12]}")
            return symbols_of(src, path)
        hardened = self.overlay[path]
        ov_src = self.git.read(hardened, path)
        if ov_src is None:
            raise ValueError(f"blob unreadable at {hardened[:12]}")
        ov = symbols_of(ov_src, path)
        up_src = self.git.read(self.ref, path)
        if up_src is None:
            return ov  # overlay-added file
        # both sides changed: upstream's new symbols plus what the overlay added
        up = symbols_of(up_src, path)
        base_src = self.git.read(self.old_base, path) if self.old_base else None
        base = symbols_of(base_src, path) if base_src else Symbols()
        merged = Symbols(
            names=up.names | (ov.names - base.names),
            open_ended=up.open_ended or ov.open_ended,
            reexports={**up.reexports, **{k: v for k, v in ov.reexports.items() if k not in base.names}},
            classes=dict(up.classes),
            fields=dict(up.fields),
            bases=dict(up.bases),
        )
        for cls, members in ov.classes.items():
            added = members - base.classes.get(cls, set())
            merged.classes[cls] = merged.classes.get(cls, set()) | added
            merged.fields[cls] = merged.fields.get(cls, set()) | (
                ov.fields.get(cls, set()) - base.fields.get(cls, set())
            )
        return merged

    def resolve_class(self, module: str, name: str, depth: int = 0) -> tuple[str, str, Symbols] | None:
        """Follow re-exports to the module that defines class `name`."""
        if depth > 5:
            return None
        sym = self.symbols(module)
        if sym is None:
            return None
        if name in sym.classes:
            return module, name, sym
        if name in sym.reexports:
            mod, orig = sym.reexports[name]
            return self.resolve_class(mod, orig, depth + 1)
        return None

    def class_members(self, module: str, name: str) -> tuple[set[str], set[str]] | None:
        hit = self.resolve_class(module, name)
        if hit is None:
            return None
        _, cls, sym = hit
        members: set[str] = set()
        fields: set[str] = set()
        seen: set[str] = set()
        stack = [cls]
        while stack:
            c = stack.pop()
            if c in seen or c not in sym.classes:
                continue
            seen.add(c)
            members |= sym.classes[c]
            fields |= sym.fields.get(c, set())
            stack.extend(sym.bases.get(c, []))
        return members, fields


# --------------------------------------------------------------------------
# overlay file analysis
# --------------------------------------------------------------------------
@dataclass
class Ref:
    module: str
    name: str | None
    line: int


@dataclass
class FieldUse:
    cls_module: str
    cls_name: str
    attr: str
    line: int
    via: str


def _dotted(node: ast.AST) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _root_name(node: ast.AST) -> str | None:
    while isinstance(node, (ast.Attribute, ast.Call, ast.Subscript)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def analyse_overlay_file(source: str, path: str) -> tuple[list[Ref], list[FieldUse]]:
    tree = ast.parse(source, filename=path)
    refs: list[Ref] = []
    plain_modules: dict[str, str] = {}  # local binding prefix -> module (import a.b [as z])
    bound: dict[str, tuple[str, str]] = {}  # local name -> (module, name) via from-import

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                refs.append(Ref(a.name, None, node.lineno))
                plain_modules[a.asname or a.name] = a.name
        elif isinstance(node, ast.ImportFrom):
            mod = resolve_relative(path, node.level, node.module)
            if mod is None:
                continue
            for a in node.names:
                if a.name == "*":
                    refs.append(Ref(mod, None, node.lineno))
                    continue
                refs.append(Ref(mod, a.name, node.lineno))
                bound[a.asname or a.name] = (mod, a.name)

    # `import a.b` / `import a.b as z`: `a.b.X` / `z.X` reads name X from module a.b
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            dotted = _dotted(node)
            if not dotted:
                continue
            for prefix, module in plain_modules.items():
                if dotted.startswith(prefix + "."):
                    rest = dotted[len(prefix) + 1:].split(".")
                    refs.append(Ref(module, rest[0], node.lineno))

    uses: list[FieldUse] = []

    def model_of(expr: ast.AST) -> tuple[str, str] | None:
        if isinstance(expr, ast.Name) and expr.id in bound:
            return bound[expr.id]
        dotted = _dotted(expr) if isinstance(expr, ast.Attribute) else None
        if dotted:
            for prefix, module in plain_modules.items():
                if dotted.startswith(prefix + ".") and dotted.count(".") == prefix.count(".") + 1:
                    return module, dotted.rsplit(".", 1)[1]
        return None

    def sender_of(call: ast.Call) -> tuple[str, str] | None:
        for kw in call.keywords:
            if kw.arg == "sender":
                return model_of(kw.value)
        return None

    # receiver bindings: function name -> model
    receivers: dict[str, tuple[str, str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and (_dotted(dec.func) or "").split(".")[-1] == "receiver":
                    m = sender_of(dec)
                    if m:
                        receivers[node.name] = m
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "connect":
            m = sender_of(node)
            if m and node.args and isinstance(node.args[0], ast.Name):
                receivers[node.args[0].id] = m

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in receivers:
            model = receivers[node.name]
            params = [a.arg for a in node.args.posonlyargs + node.args.args]
            inst = "instance" if "instance" in params else (params[1] if len(params) > 1 else None)
            if not inst:
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) and sub.value.id == inst:
                    uses.append(FieldUse(model[0], model[1], sub.attr, sub.lineno, f"{node.name}({inst})"))
                elif (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id in ("getattr", "hasattr")
                    and len(sub.args) >= 2
                    and isinstance(sub.args[0], ast.Name)
                    and sub.args[0].id == inst
                    and isinstance(sub.args[1], ast.Constant)
                    and isinstance(sub.args[1].value, str)
                ):
                    uses.append(FieldUse(model[0], model[1], sub.args[1].value, sub.lineno,
                                         f"{sub.func.id}({inst}, ...)"))

    # ORM lookups rooted at an imported class: Model.objects.filter(field__x=...)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ORM_METHODS):
            continue
        root = _root_name(node.func)
        if not root or root not in bound:
            continue
        chain = _dotted_chain_names(node.func)
        if "objects" not in chain and not any(c.endswith("_set") for c in chain):
            continue
        model = bound[root]
        for kw in node.keywords:
            if kw.arg and kw.arg not in ("defaults", "create_defaults"):
                uses.append(FieldUse(model[0], model[1], kw.arg.split("__")[0], node.lineno,
                                     f"{root}...{node.func.attr}(kw)"))
        if node.func.attr in ("order_by", "values", "values_list", "only", "defer",
                              "select_related", "latest", "earliest"):
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    name = arg.value.lstrip("-").split("__")[0]
                    if name and name != "?":
                        uses.append(FieldUse(model[0], model[1], name, node.lineno,
                                             f"{root}...{node.func.attr}('{arg.value}')"))
    return refs, uses


def _dotted_chain_names(node: ast.AST) -> list[str]:
    names = []
    while isinstance(node, (ast.Attribute, ast.Call)):
        if isinstance(node, ast.Attribute):
            names.append(node.attr)
            node = node.value
        else:
            node = node.func
    return names


# --------------------------------------------------------------------------
# the gate
# --------------------------------------------------------------------------
@dataclass
class Finding:
    file: str
    line: int
    kind: str
    reference: str
    detail: str


@dataclass
class Report:
    repo: str
    hardened: str
    upstream: str
    old_base: str
    overlay_base: str
    target: str
    notes: list[str] = field(default_factory=list)
    overlay_files: int = 0
    overlay_python: list[str] = field(default_factory=list)
    not_analysed: list[str] = field(default_factory=list)
    upstream_deleted_py: int = 0
    upstream_renamed_py: int = 0
    references_checked: int = 0
    field_uses_checked: int = 0
    findings: list[Finding] = field(default_factory=list)
    unmeasured: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        if self.findings:
            return EXIT_FINDINGS
        if self.unmeasured:
            return EXIT_UNMEASURED
        return EXIT_CLEAN


def run_gate(repo: Path, upstream: str, hardened: str, old_base: str | None) -> Report:
    git = Git(repo)
    if not (repo / ".git").exists() and git.run("rev-parse", "--git-dir", check=False).returncode != 0:
        raise Unmeasurable(f"not a git repository: {repo}")
    new_tip = git.rev(upstream)
    hard = git.rev(hardened)
    notes: list[str] = []

    if old_base:
        ob = git.rev(old_base)
        if not git.is_ancestor(ob, new_tip):
            mb = git.merge_base(ob, new_tip)
            notes.append(
                f"--old-base {ob[:12]} is not on upstream's history; using merge-base({ob[:12]}, "
                f"{new_tip[:12]}) = {mb[:12]}"
            )
            ob = mb
    else:
        ob = git.merge_base(hard, new_tip)
    if ob == new_tip:
        raise Unmeasurable(
            "old base equals the new upstream tip, so the upstream range is empty -- nothing was "
            "measured. Pass --old-base <the Hardened commit before the sync>."
        )

    overlay_base = git.merge_base(new_tip, hard)
    merged = git.is_ancestor(new_tip, hard)

    overlay_rows = [r for r in git.name_status(overlay_base, hard, renames=False) if r[0] in ("A", "M")]
    overlay_paths = sorted(r[2] for r in overlay_rows)
    overlay_py = [p for p in overlay_paths if p.endswith(".py")]

    if merged:
        target = Tree(git, hard)
        target_desc = f"{hard[:12]} (hardened; already contains the upstream tip)"
    else:
        target = Tree(git, new_tip, overlay={p: hard for p in overlay_py}, old_base=ob)
        target_desc = f"{new_tip[:12]} + overlay files from {hard[:12]} (merge not yet made)"
    old = Tree(git, ob)

    up_rows = git.name_status(ob, new_tip, renames=True)
    renamed_to = {r[1]: r[2] for r in up_rows if r[0] == "R" and r[1].endswith(".py")}
    deleted = {r[1] for r in up_rows if r[0] == "D" and r[1].endswith(".py")}

    rep = Report(
        repo=str(repo),
        hardened=hard,
        upstream=new_tip,
        old_base=ob,
        overlay_base=overlay_base,
        target=target_desc,
        notes=notes,
        overlay_files=len(overlay_paths),
        overlay_python=overlay_py,
        not_analysed=[p for p in overlay_paths if not p.endswith(".py")],
        upstream_deleted_py=len(deleted),
        upstream_renamed_py=len(renamed_to),
    )
    rng = f"{ob[:8]}..{new_tip[:8]}"

    def gone_detail(module: str) -> str:
        path = old.index[module]
        if path in renamed_to:
            return f"{path} was renamed upstream to {renamed_to[path]} ({rng})"
        if path in deleted:
            return f"{path} was deleted upstream ({rng})"
        return f"{path} no longer exists in the target tree ({rng})"

    seen: set[tuple] = set()

    def add(f: Finding) -> None:
        key = (f.file, f.line, f.kind, f.reference)
        if key not in seen:
            seen.add(key)
            rep.findings.append(f)

    for path in overlay_py:
        src = git.read(hard, path)
        if src is None:
            rep.unmeasured.append(f"{path}: blob unreadable at {hard[:12]}")
            continue
        try:
            refs, uses = analyse_overlay_file(src, path)
        except (SyntaxError, ValueError) as exc:
            rep.unmeasured.append(f"{path}: cannot parse overlay file: {exc}")
            continue

        for ref in refs:
            mod = ref.module
            if mod not in old.index:
                continue  # not an upstream module at old-base (third-party or overlay-own)
            rep.references_checked += 1
            label = f"{mod}.{ref.name}" if ref.name else mod
            if mod not in target.index:
                add(Finding(path, ref.line, "module-removed", label,
                            f"imports {label}; {gone_detail(mod)}"))
                continue
            if not ref.name:
                continue
            sub = f"{mod}.{ref.name}"
            if sub in target.index:
                continue
            if sub in old.index:
                add(Finding(path, ref.line, "module-removed", sub, f"imports {sub}; {gone_detail(sub)}"))
                continue
            try:
                before = old.symbols(mod)
                after = target.symbols(mod)
            except Unmeasurable as exc:
                rep.unmeasured.append(f"{path}:{ref.line} {label}: {exc}")
                continue
            if before is None or after is None:
                continue
            if ref.name not in before.names:
                if before.open_ended:
                    rep.unmeasured.append(
                        f"{path}:{ref.line} {label}: old {mod} re-exports via * or __getattr__; "
                        "cannot tell whether the name existed")
                continue
            if ref.name in after.names:
                continue
            if after.open_ended:
                rep.unmeasured.append(
                    f"{path}:{ref.line} {label}: {mod} now re-exports via * or __getattr__; "
                    "cannot prove the name is gone")
                continue
            add(Finding(path, ref.line, "name-removed", label,
                        f"{mod} ({target.index[mod]}) no longer defines or re-exports {ref.name} ({rng})"))

        members_cache: dict[tuple[str, str], tuple[set[str], set[str], set[str]] | None] = {}
        for use in uses:
            key = (use.cls_module, use.cls_name)
            if key not in members_cache:
                try:
                    before = old.class_members(*key) if use.cls_module in old.index else None
                    after = target.class_members(*key) if use.cls_module in target.index else None
                except Unmeasurable as exc:
                    rep.unmeasured.append(f"{path}:{use.line} {use.cls_name}.{use.attr}: {exc}")
                    members_cache[key] = None
                    continue
                if before is None or after is None:
                    members_cache[key] = None
                else:
                    removed = before[1] - after[0]  # fields that were declared and are no longer members
                    added = after[1] - before[1]
                    members_cache[key] = (removed, added, after[0])
            info = members_cache[key]
            if info is None:
                continue
            rep.field_uses_checked += 1
            removed, added, _ = info
            if use.attr in removed:
                hint = f"; fields added to {use.cls_name} in the same range: {', '.join(sorted(added))}" if added else ""
                add(Finding(path, use.line, "field-removed", f"{use.cls_name}.{use.attr}",
                            f"{use.via} reads {use.cls_name}.{use.attr}, a field of "
                            f"{use.cls_module}.{use.cls_name} that is gone at the target ({rng}){hint}"))

    rep.findings.sort(key=lambda f: (f.file, f.line, f.kind, f.reference))
    return rep


def render_text(rep: Report) -> str:
    out = [
        "fork-overlay-gate",
        f"  repo          {rep.repo}",
        f"  hardened      {rep.hardened[:12]}",
        f"  upstream tip  {rep.upstream[:12]}",
        f"  old base      {rep.old_base[:12]}",
        f"  overlay base  {rep.overlay_base[:12]}  (merge-base(upstream, hardened))",
        f"  target tree   {rep.target}",
    ]
    out += [f"  note: {n}" for n in rep.notes]
    out.append(
        f"  overlay surface: {rep.overlay_files} files, {len(rep.overlay_python)} Python analysed, "
        f"{len(rep.not_analysed)} non-Python NOT analysed"
    )
    out.append(
        f"  upstream range: {rep.upstream_deleted_py} .py deleted, {rep.upstream_renamed_py} .py renamed; "
        f"{rep.references_checked} upstream references and {rep.field_uses_checked} model-field uses checked"
    )
    if rep.findings:
        out.append(f"FINDINGS ({len(rep.findings)}):")
        for f in rep.findings:
            out.append(f"  {f.file}:{f.line}: [{f.kind}] {f.detail}")
    if rep.unmeasured:
        out.append(f"COULD NOT MEASURE ({len(rep.unmeasured)}):")
        out += [f"  {u}" for u in rep.unmeasured]
    verdict = {EXIT_CLEAN: "CLEAN", EXIT_FINDINGS: "FINDINGS", EXIT_UNMEASURED: "COULD-NOT-MEASURE"}
    out.append(f"verdict: {verdict[rep.exit_code]} (exit {rep.exit_code})")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, help="path to the fork checkout (blobless clone is fine)")
    ap.add_argument("--upstream", required=True, help="new upstream tip ref (e.g. upstream/master or a sha)")
    ap.add_argument("--hardened", required=True, help="overlay ref: the Hardened branch, or the sync-merge PR head")
    ap.add_argument("--old-base", default=None,
                    help="upstream base before the sync (default merge-base(hardened, upstream)); "
                         "a Hardened commit is accepted and replaced by its merge-base with upstream")
    ap.add_argument("--json", action="store_true", help="emit the report as JSON")
    args = ap.parse_args(argv)

    try:
        rep = run_gate(Path(args.repo).resolve(), args.upstream, args.hardened, args.old_base)
    except Unmeasurable as exc:
        if args.json:
            print(json.dumps({"exit_code": EXIT_UNMEASURED, "verdict": "COULD-NOT-MEASURE", "error": str(exc)}))
        else:
            print(f"fork-overlay-gate: COULD-NOT-MEASURE: {exc}", file=sys.stderr)
            print("verdict: COULD-NOT-MEASURE (exit 3)")
        return EXIT_UNMEASURED

    if args.json:
        payload = asdict(rep)
        payload["exit_code"] = rep.exit_code
        payload["verdict"] = {0: "CLEAN", 1: "FINDINGS", 3: "COULD-NOT-MEASURE"}[rep.exit_code]
        print(json.dumps(payload, indent=2))
    else:
        print(render_text(rep))
    return rep.exit_code


if __name__ == "__main__":
    sys.exit(main())
