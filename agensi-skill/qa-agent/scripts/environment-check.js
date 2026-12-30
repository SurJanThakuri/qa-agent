#!/usr/bin/env node
// qa-agent environment check (read-only).
//
// Usage:  node environment-check.js [--repo <path-to-qa-agent-checkout>] [--json]
//
// What it does:
//   - Looks for git, uv, adb and appium on PATH and prints their versions.
//   - With --repo, checks that the folder looks like a qa-agent checkout and whether `uv sync` has run.
// What it never does: use a shell, touch the network, read environment-variable values,
// write files, or read any file other than <repo>/backend/pyproject.toml.
// Self-contained on purpose: no dependencies, no other package files.

"use strict";

// Loaded in main() with import(), which works whether Node treats this file as CommonJS or as an
// ES module (a parent folder's package.json with "type": "module" makes it one).
let fs, path, execFileSync;

const isWin = process.platform === "win32";

function parseArgs(argv) {
  const out = { repo: null, json: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--json") out.json = true;
    else if (a === "--repo") {
      const v = argv[i + 1];
      if (!v || v.startsWith("--")) fail("--repo needs a path");
      out.repo = v;
      i++;
    } else if (a === "--help" || a === "-h") {
      console.log("Usage: node environment-check.js [--repo <path>] [--json]");
      process.exit(0);
    } else fail(`Unknown argument: ${a}`);
  }
  return out;
}

function fail(msg) {
  console.error(`environment-check: ${msg}`);
  process.exit(3);
}

// Find an executable on PATH without spawning a shell.
function findOnPath(name) {
  const dirs = (process.env.PATH || "").split(path.delimiter).filter(Boolean);
  const exts = isWin ? ["", ".exe", ".cmd", ".bat"] : [""];
  for (const dir of dirs) {
    for (const ext of exts) {
      const p = path.join(dir, name + ext);
      try {
        const st = fs.statSync(p);
        if (st.isFile()) return p;
      } catch {
        /* not here */
      }
    }
  }
  return null;
}

// Run `<binary> <args>` directly (no shell). .cmd/.bat shims are not executed; we only report them.
function version(binPath, args) {
  if (/\.(cmd|bat)$/i.test(binPath)) return "found (version not checked)";
  try {
    const out = execFileSync(binPath, args, {
      encoding: "utf8",
      timeout: 10000,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    return (out.split(/\r?\n/).find((l) => l.trim()) || "").trim().slice(0, 120);
  } catch {
    return "found (version check failed)";
  }
}

function checkTool(name, args, required, purpose, fix) {
  const p = findOnPath(name);
  return {
    name,
    ok: p ? true : required ? false : null,
    detail: p ? version(p, args) : "not found on PATH",
    purpose,
    fix: p ? "" : fix,
  };
}

function checkRepo(repoArg) {
  const resolved = path.resolve(repoArg);
  const res = { name: "qa-agent checkout", ok: false, detail: "", fix: "", path: resolved };
  let st;
  try {
    st = fs.statSync(resolved);
  } catch {
    res.detail = "folder does not exist";
    res.fix = "git clone https://github.com/SurJanThakuri/qa-agent.git";
    return [res];
  }
  if (!st.isDirectory()) {
    res.detail = "not a folder";
    return [res];
  }
  const pyproject = path.join(resolved, "backend", "pyproject.toml");
  const cli = path.join(resolved, "backend", "qa_agent", "cli.py");
  let isQa = false;
  try {
    const text = fs.readFileSync(pyproject, "utf8");
    isQa = /^name\s*=\s*"qa-agent"/m.test(text) && fs.existsSync(cli);
  } catch {
    isQa = false;
  }
  if (!isQa) {
    res.detail = "no backend/pyproject.toml for qa-agent here";
    res.fix = "pass the folder that contains backend/ and configs/";
    return [res];
  }
  res.ok = true;
  res.detail = "looks like a qa-agent checkout";
  const venv = fs.existsSync(path.join(resolved, "backend", ".venv"));
  return [
    res,
    {
      name: "backend installed (uv sync)",
      ok: venv ? true : false,
      detail: venv ? "backend/.venv exists" : "backend/.venv missing",
      fix: venv ? "" : "cd backend && uv sync && uv run playwright install chromium",
    },
  ];
}

async function main() {
  fs = await import("node:fs");
  path = await import("node:path");
  ({ execFileSync } = await import("node:child_process"));

  const args = parseArgs(process.argv.slice(2));
  const major = Number(process.versions.node.split(".")[0]);
  const checks = [
    {
      name: "node",
      ok: major >= 18,
      detail: process.versions.node,
      purpose: "this script, Appium, dashboard",
      fix: major >= 18 ? "" : "install Node.js 18+",
    },
    checkTool("git", ["--version"], true, "clone qa-agent", "install git"),
    checkTool("uv", ["--version"], true, "Python + backend packages", "install uv (see references/setup.md)"),
    checkTool("adb", ["version"], false, "Android only", "install Android SDK platform-tools"),
    checkTool("appium", ["--version"], false, "Android only", "npm install -g appium && appium driver install uiautomator2"),
  ];
  if (args.repo) checks.push(...checkRepo(args.repo));

  const requiredFailed = checks.some((c) => c.ok === false);
  if (args.json) {
    console.log(JSON.stringify({ platform: process.platform, checks, ready: !requiredFailed }, null, 2));
  } else {
    for (const c of checks) {
      const icon = c.ok === true ? "OK  " : c.ok === null ? "WARN" : "FAIL";
      console.log(`[${icon}] ${c.name}: ${c.detail}${c.purpose ? ` (${c.purpose})` : ""}`);
      if (c.fix) console.log(`       fix: ${c.fix}`);
    }
    console.log(
      requiredFailed
        ? "\nSome required checks failed."
        : "\nBasics present. Next: cd <qa-agent>/backend && uv run qa doctor"
    );
  }
  process.exit(requiredFailed ? 1 : 0);
}

main().catch((err) => fail(err.message));
