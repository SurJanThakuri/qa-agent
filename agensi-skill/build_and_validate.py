"""Validate the Agensi skill package and build dist/qa-agent-agensi.zip.

Run from the repo root (stdlib only):

    uv run --no-project python agensi-skill/build_and_validate.py            # validate + build
    uv run --no-project python agensi-skill/build_and_validate.py --check    # validate only

With the backend installed, it also checks every `qa ...` command and `--flag` in the docs against
the real CLI help (`uv run --project backend qa <cmd> --help`). Exit 0 = all checks passed.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SKILL_DIR = HERE / "qa-agent"
OUT_ZIP = REPO / "dist" / "qa-agent-agensi.zip"

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_FILES = 1000
MAX_SCRIPT_BYTES = 20 * 1024
ALLOWED_EXT = {".md", ".js", ".txt", ".json", ".yaml", ".yml"}
BANNED_EXT = {
    ".exe", ".dll", ".so", ".dylib", ".bin", ".app", ".dmg", ".msi", ".deb", ".rpm",
    ".wasm", ".class", ".jar", ".war", ".pyc", ".zip",
}
BANNED_DIRS = {"node_modules", ".venv", "venv", "site-packages", "__pycache__", ".git", "dist"}
NAME_OK = re.compile(r"^[A-Za-z0-9 ._-]+$")
SECRET_PATTERNS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"), "Anthropic key"),
    (re.compile(r"sk-or-[A-Za-z0-9_-]{10,}"), "OpenRouter key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (re.compile(r"(?i)\b(api[_-]?key|password|secret|token)\s*[:=]\s*['\"]?[A-Za-z0-9/+_-]{16,}"), "inline secret"),
]
SCRIPT_DANGER = [
    (re.compile(r"shell\s*:\s*true"), "spawn with shell:true"),
    (re.compile(r"\bexecSync\s*\(|\bexec\s*\("), "child_process exec (shell)"),
    (re.compile(r"\beval\s*\(|new Function\s*\("), "eval"),
    (re.compile(r"curl[^\n|]*\|\s*(ba)?sh"), "curl | sh"),
    (re.compile(r"\bfetch\s*\(|https?\.request\s*\(|\bnet\.connect"), "network call"),
    (re.compile(r"process\.env\.(?!PATH\b)[A-Z_]+"), "reads env var other than PATH"),
    (re.compile(r"require\(\s*['\"]\.\.?/"), "requires another package file"),
    (re.compile(r"writeFile|appendFile|unlink|rmSync|rmdir"), "writes or deletes files"),
]

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))


def package_files() -> list[Path]:
    return sorted(p for p in SKILL_DIR.rglob("*") if p.is_file() or p.is_symlink())


def parse_frontmatter(text: str) -> dict[str, str] | None:
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    if not m:
        return None
    fm: dict[str, str] = {}
    for line in m.group(1).splitlines():
        km = re.match(r"^([A-Za-z_][\w-]*):\s?(.*)$", line)  # top-level keys only
        if km:
            fm[km.group(1)] = km.group(2).strip().strip('"')
    return fm


def validate_structure(files: list[Path]) -> None:
    skill_md = SKILL_DIR / "SKILL.md"
    check("SKILL.md exists at package root", skill_md.is_file())
    check("file count <= 1000", len(files) <= MAX_FILES, str(len(files)))
    bad_names, banned, symlinks, odd_ext = [], [], [], []
    for p in files:
        rel = p.relative_to(SKILL_DIR)
        if p.is_symlink():
            symlinks.append(str(rel))
        for part in rel.parts:
            if not NAME_OK.match(part) or part.startswith("-") or len(part.encode()) > 255:
                bad_names.append(str(rel))
            if part in BANNED_DIRS:
                banned.append(str(rel))
        ext = p.suffix.lower()
        if ext in BANNED_EXT or ext not in ALLOWED_EXT:
            odd_ext.append(str(rel))
        if ext in {".md", ".js", ".txt", ".json", ".yaml", ".yml"}:
            data = p.read_bytes()
            if b"\x00" in data:
                odd_ext.append(f"{rel} (binary content)")
    check("no symlinks", not symlinks, ", ".join(symlinks))
    check("file names use allowed characters", not bad_names, ", ".join(bad_names))
    check("no node_modules/venv/site-packages/caches", not banned, ", ".join(banned))
    check("no binaries or unexpected file types", not odd_ext, ", ".join(odd_ext))


def validate_frontmatter() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    fm = parse_frontmatter(text)
    check("frontmatter present", fm is not None)
    if fm is None:
        return
    name = fm.get("name", "")
    desc = fm.get("description", "")
    check("name: lowercase-hyphen, <= 64 chars", bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)) and len(name) <= 64, name)
    check("name matches source folder", name == SKILL_DIR.name, f"{name} vs {SKILL_DIR.name}")
    check("description present, <= 1024 chars", 0 < len(desc) <= 1024, f"{len(desc)} chars")
    allowed = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
    extra = set(fm) - allowed
    check("only portable frontmatter keys", not extra, ", ".join(sorted(extra)))
    if "compatibility" in fm:
        check("compatibility <= 500 chars", len(fm["compatibility"]) <= 500, f"{len(fm['compatibility'])} chars")


def validate_links(files: list[Path]) -> None:
    broken = []
    link_re = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
    path_re = re.compile(r"(?<![\w/.-])((?:references|scripts)/[\w.-]+\.(?:md|js))")
    for p in files:
        if p.suffix != ".md":
            continue
        text = p.read_text(encoding="utf-8")
        targets = set(link_re.findall(text)) | set(path_re.findall(text))
        for t in targets:
            if re.match(r"^[a-z]+:", t):
                continue  # external URL
            base = SKILL_DIR if path_re.fullmatch(t) and not (p.parent / t).exists() else p.parent
            if not (base / t).resolve().exists():
                broken.append(f"{p.relative_to(SKILL_DIR)} -> {t}")
    check("internal references resolve", not broken, "; ".join(broken))
    orphans = [
        str(f.relative_to(SKILL_DIR))
        for f in files
        if f.name != "SKILL.md"
        and f.relative_to(SKILL_DIR).as_posix() not in (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    ]
    check("every file is referenced from SKILL.md", not orphans, ", ".join(orphans))


def validate_secrets(files: list[Path]) -> None:
    hits = []
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        for rx, label in SECRET_PATTERNS:
            for m in rx.finditer(text):
                hits.append(f"{p.relative_to(SKILL_DIR)}: {label} ({m.group(0)[:12]}...)")
    check("no secrets or credentials", not hits, "; ".join(hits))


def validate_scripts(files: list[Path]) -> None:
    for p in files:
        if p.suffix != ".js":
            continue
        rel = p.relative_to(SKILL_DIR)
        text = p.read_text(encoding="utf-8")
        check(f"{rel}: <= 20 KB", len(text.encode()) <= MAX_SCRIPT_BYTES, f"{len(text.encode())} bytes")
        code = "\n".join(re.sub(r"//.*$", "", ln) for ln in text.splitlines())  # ignore comments
        found = [label for rx, label in SCRIPT_DANGER if rx.search(code)]
        check(f"{rel}: no risky patterns", not found, ", ".join(found))
        node = shutil.which("node")
        if node:
            r = subprocess.run([node, "--check", str(p)], capture_output=True, text=True)
            check(f"{rel}: node --check", r.returncode == 0, r.stderr.strip()[:200])
            r = subprocess.run([node, str(p), "--json"], capture_output=True, text=True, timeout=60)
            check(f"{rel}: runs standalone (exit 0/1)", r.returncode in (0, 1), r.stderr.strip()[:200])


def validate_text(files: list[Path]) -> None:
    pipe = re.compile(r"(curl|wget|irm|iwr)[^\n|]*\|\s*(ba|z)?(sh|iex)\b")
    hits = [p.name for p in files if pipe.search(p.read_text(encoding="utf-8"))]
    check("no download-and-run commands in docs", not hits, ", ".join(hits))
    listing = (HERE / "LISTING.md").read_text(encoding="utf-8")
    summary = listing.split("## Summary (max 300 chars)")[1].strip().splitlines()[0]
    check("LISTING: summary <= 300 chars", len(summary) <= 300, f"{len(summary)} chars")
    check("LISTING: no outbound links", not re.search(r"https?://", listing))


def qa_help(args: list[str]) -> str | None:
    uv = shutil.which("uv")
    if not uv or not (REPO / "backend" / "pyproject.toml").exists():
        return None
    env = {**os.environ, "PYTHONUTF8": "1", "COLUMNS": "200", "NO_COLOR": "1", "TERM": "dumb"}
    r = subprocess.run(
        [uv, "run", "--project", str(REPO / "backend"), "qa", *args, "--help"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=180,
    )
    return r.stdout if r.returncode == 0 else ""


def validate_commands(files: list[Path]) -> None:
    root_help = qa_help([])
    if root_help is None:
        check("qa commands match the real CLI", True, "skipped: backend not installed here")
        return
    cmd_re = re.compile(r"\bqa ((?:apps|findings|cases) [a-z]+|run|report|desktop|serve|doctor)\b([^\n`]*)")
    seen: dict[str, set[str]] = {}
    unknown = []
    for p in files:
        if p.suffix != ".md":
            continue
        text = p.read_text(encoding="utf-8").replace("\\\n", " ")
        for m in re.finditer(r"\bqa ([a-z]+)(?: ([a-z]+))?", text):
            if m.group(1) in {"apps", "findings", "cases"} and m.group(2):
                continue
            if m.group(1) not in {"run", "report", "desktop", "serve", "doctor", "apps", "findings", "cases"}:
                unknown.append(f"{p.name}: qa {m.group(1)}")
        for m in cmd_re.finditer(text):
            seen.setdefault(m.group(1), set()).update(re.findall(r"(?<![\w-])--[a-z][a-z-]*", m.group(2)))
    check("only real qa subcommands are used", not unknown, ", ".join(sorted(set(unknown))))
    bad = []
    for cmd, flags in sorted(seen.items()):
        h = qa_help(cmd.split())
        if not h:
            bad.append(f"qa {cmd} (no help)")
            continue
        real = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", h))
        bad += [f"qa {cmd} {f}" for f in sorted(flags - real)]
    check("all qa subcommands and flags exist in CLI help", not bad, ", ".join(bad))


def build(files: list[Path]) -> None:
    OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    if OUT_ZIP.exists():
        OUT_ZIP.unlink()
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            info = zipfile.ZipInfo(p.relative_to(SKILL_DIR).as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes().replace(b"\r\n", b"\n"))
    size = OUT_ZIP.stat().st_size
    check("ZIP < 50 MB", size < MAX_ZIP_BYTES, f"{size} bytes")
    with zipfile.ZipFile(OUT_ZIP) as z:
        names = z.namelist()
        check("ZIP: SKILL.md at root", "SKILL.md" in names)
        check("ZIP: forward-slash paths, no absolute or '..'", all("\\" not in n and not n.startswith("/") and ".." not in n for n in names))
        check("ZIP: integrity test", z.testzip() is None)
        check("ZIP: same files as package", len(names) == len(files), f"{len(names)} entries")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="validate only, don't build the ZIP")
    a = ap.parse_args()
    files = package_files()
    validate_structure(files)
    validate_frontmatter()
    validate_links(files)
    validate_secrets(files)
    validate_scripts(files)
    validate_text(files)
    validate_commands(files)
    if not a.check and all(ok for _, ok, _ in results):
        build(files)
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    failed = [r for r in results if not r[1]]
    if failed:
        print(f"\n{len(failed)} check(s) failed." + ("" if a.check else " ZIP not built."))
        return 1
    print("\nAll checks passed." + ("" if a.check else f" Built {OUT_ZIP.relative_to(REPO)}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
