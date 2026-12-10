#!/usr/bin/env python3
"""Browser flow for the comment loop — the only test here that EXECUTES the comment client.

usage: browser_comments.py [<cases.json>]

node --check cannot see a duplicate function name, a swallowed click or a frame
that drifts when the dock opens — only a real browser can. This driver runs the
injected demo page in a real Chrome (rodney, named session) against the local
throway stand-in (throway_mock.py) and walks a case list:

    tests/visualize/fixtures/comments/browser/cases.json   the flow (config, not code)
    tests/visualize/fixtures/comments/browser/*.js         one JS EXPRESSION per step

A step is ``{"name": …, "do": js|click|input|press|wait|reload, …}``; a ``js`` step's
``expect`` is a subset check on the returned object (``"key~": "…"`` = substring).
Output is one line per step for the bash suite to count:

    PASS <name> · FAIL <name>: <detail> · SKIP <reason>

Run by tests/visualize/test.sh under LIVE_OK=1 (real Chrome on the desktop).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CASES = HERE / "fixtures" / "comments" / "browser" / "cases.json"
PAGE = REPO / "skills" / "visualize" / "examples" / "comments-demo.html"
INJECT = REPO / "skills" / "visualize" / "scripts" / "inject_comments.py"
MOCK = HERE / "throway_mock.py"
# The client is a module of the store (throway >= 1.69.0, throway/static/comments.{js,css}).
# This flow drives the checkout under .links/throway (or $THROWAY_STATIC) — without one it
# skips honestly: the client's home, and its release gate, is the throway repo.
STATIC = Path(os.environ.get("THROWAY_STATIC") or REPO / ".links" / "throway" / "throway" / "static")
SESSION = f"visualize-cmt-{os.getpid()}"
STEP_TIMEOUT = 30


def rodney(*args: str, timeout: int = STEP_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """Run one rodney command in this run's own session.

    Args:
        args: Command and arguments after ``rodney --session <name>``.
        timeout: Seconds before the call is given up.

    Returns:
        The completed process (stdout + stderr captured).

    Raises:
        subprocess.TimeoutExpired: When rodney does not answer in time.
    """
    return subprocess.run(
        ["rodney", "--session", SESSION, *args], capture_output=True, text=True, timeout=timeout
    )


def say(kind: str, name: str, detail: str = "") -> None:
    """Print one machine-readable result line.

    Args:
        kind: ``PASS``, ``FAIL`` or ``SKIP``.
        name: The step's name.
        detail: Failure detail or skip reason.
    """
    print(f"{kind} {name}" + (f": {detail[:300]}" if detail else ""))


def check(expect: dict, got: object) -> str:
    """Return ``""`` when ``expect`` is a subset of ``got``, else the first mismatch.

    Args:
        expect: Expected keys/values; a key ending in ``~`` is a substring test.
        got: The object the browser returned.
    """
    if not isinstance(got, dict):
        return f"not an object: {str(got)[:120]}"
    for key, want in expect.items():
        if key.endswith("~"):
            have = str(got.get(key[:-1], ""))
            if str(want) not in have:
                return f"{key} wants {want!r} in {have!r}"
        elif got.get(key) != want:
            return f"{key}: want {want!r}, got {got.get(key)!r}"
    return ""


def main(argv: list[str]) -> int:
    """Walk the case list in a real browser; print PASS/FAIL/SKIP per step.

    Args:
        argv: ``[<cases.json>]``.
    """
    cases_path = Path(argv[0]) if argv else CASES
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    base = cases_path.parent
    if not _which("rodney"):
        say("SKIP", "browser flow", "rodney not installed")
        return 0

    if not (STATIC / "comments.js").is_file():
        say("SKIP", "browser flow", f"no throway checkout with the comment client at {STATIC}")
        return 0

    tmp = Path(tempfile.mkdtemp(prefix="vis-cmt-"))
    state = tmp / "state"
    (state / "files" / "cmt-demo").mkdir(parents=True)
    page = state / "files" / "cmt-demo" / "cmt-demo.html"
    inject = subprocess.run([sys.executable, str(INJECT), str(PAGE), str(page)], capture_output=True, text=True)
    if inject.returncode != 0:
        say("FAIL", "inject the demo page", inject.stderr.strip())
        return 0
    port_file = tmp / "port"
    mock = subprocess.Popen([sys.executable, str(MOCK), str(state), str(port_file), str(STATIC)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    started = False
    try:
        port = _wait_port(port_file)
        if not port:
            say("FAIL", "throway mock", "did not bind a port")
            return 0
        if rodney("start").returncode != 0:
            say("SKIP", "browser flow", "rodney could not start Chrome")
            return 0
        started = True
        rodney("viewport", "1280", "860")
        rodney("open", f"http://127.0.0.1:{port}/throway/d/cmt-demo/cmt-demo.html")
        time.sleep(1.2)
        timeouts = 0
        for case in cases:
            name, kind = case["name"], case["do"]
            try:
                if kind == "js":
                    out = rodney("js", (base / case["js"]).read_text(encoding="utf-8")).stdout.strip()
                    if out.startswith("error"):
                        say("FAIL", name, out)
                        continue
                    try:
                        got = json.loads(out)
                    except ValueError:
                        say("FAIL", name, f"no JSON from the browser: {out[:160]}")
                        continue
                    miss = check(case.get("expect", {}), got)
                    say("FAIL" if miss else "PASS", name, miss)
                elif kind in ("click", "input", "press"):
                    if kind == "click":
                        args = [case["sel"]]
                    elif kind == "input":
                        args = [case["sel"], case["text"]]
                    else:
                        args = [case["key"]]
                    _report(rodney(kind, *args), name)
                elif kind == "wait":
                    time.sleep(case["ms"] / 1000)
                elif kind == "reload":
                    _report(rodney("reload"), name)
                    time.sleep(1.5)
                else:
                    say("FAIL", name, f"unknown step kind {kind!r}")
            except subprocess.TimeoutExpired:
                timeouts += 1
                say("FAIL", name, f"rodney did not answer within {STEP_TIMEOUT}s")
                if timeouts >= 2:
                    say("SKIP", "remaining steps", "rodney session wedged after two timeouts")
                    break
    finally:
        if started:
            try:
                rodney("stop", timeout=15)
            except subprocess.TimeoutExpired:
                say("SKIP", "rodney stop", "session wedged — Chrome of session " + SESSION + " may linger")
        mock.terminate()
        try:
            mock.wait(timeout=5)
        except subprocess.TimeoutExpired:
            mock.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def _report(r: subprocess.CompletedProcess[str], name: str) -> None:
    """Print PASS or FAIL for a plain rodney command.

    Args:
        r: The completed rodney call.
        name: The step's name.
    """
    if r.returncode == 0:
        say("PASS", name)
    else:
        say("FAIL", name, (r.stderr or r.stdout).strip())


def _which(cmd: str) -> bool:
    """Return whether ``cmd`` is on PATH.

    Args:
        cmd: Command name.
    """
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if d and (Path(d) / cmd).exists():
            return True
    return False


def _wait_port(port_file: Path, seconds: float = 6.0) -> str:
    """Wait for the mock to publish its port; return it, or ``""``.

    Args:
        port_file: File the mock writes its port into.
        seconds: How long to wait.
    """
    deadline = time.time() + seconds
    while time.time() < deadline:
        if port_file.exists() and port_file.read_text().strip():
            return port_file.read_text().strip()
        time.sleep(0.1)
    return ""


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
