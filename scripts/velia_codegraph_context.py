"""Read-only CodeGraph helper for a developer's exact local Git checkout.

Run explicitly after installing the pinned MIT CodeGraph CLI (1.6.7).
No cloud index, no telemetry, no paid models, no automatic installation.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

# Reuse production's source redaction and sensitive path policy.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.velia_repository_context_security import redact_source, sensitive_context_path

MAX_BLOCKS = 24
MAX_OUTPUT = 24000


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, timeout=10).stdout


def pack_graph(repo, commit, graph, max_chars=12000):
    """Treat graph results only as range hints; re-read content from the exact Git commit."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Exact commit required")
    lines_by_path = {}
    chunks = []
    used = 0
    for block in graph.get("codeBlocks", [])[:MAX_BLOCKS]:
        if not isinstance(block, dict):
            continue
        path = block.get("filePath")
        start, end = block.get("startLine"), block.get("endLine")
        if not isinstance(path, str) or not path or len(path)>500 or chr(92) in path or ":" in path or "\n" in path:
            continue
        p = PurePosixPath(path)
        if p.is_absolute() or ".." in p.parts or ".git" in p.parts or sensitive_context_path(path):
            continue
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= start+400:
            continue
        if path not in lines_by_path:
            try:
                # Refuse symlinks/submodules; only regular blobs are eligible.
                record = git(repo, "ls-tree", commit, "--", path).decode().split("\t",1)[0]
                if not record.startswith(("100644 blob ", "100755 blob ")):
                    continue
                size = int(git(repo, "cat-file", "-s", f"{commit}:{path}"))
                if size > 1_000_000:
                    continue
                lines_by_path[path] = redact_source(git(repo,"show",f"{commit}:{path}").decode("utf-8")).splitlines()
            except (subprocess.SubprocessError, ValueError, UnicodeError):
                continue
        lines=lines_by_path[path]
        if end > len(lines):
            continue
        content = "\n".join(f"{i}: {lines[i-1]}" for i in range(start,end+1))
        chunk = f"FILE {path} [L{start}-L{end}]\n{content}\nEND FILE\n"
        if used+len(chunk)>min(max_chars,MAX_OUTPUT) or chunk in chunks:
            continue
        chunks.append(chunk)
        used+=len(chunk)
    return "".join(chunks)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("query")
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--commit", required=True)
    p.add_argument("--codegraph", default="codegraph")
    args=p.parse_args()
    repo=args.repo.resolve()
    if git(repo,"rev-parse","HEAD").decode().strip()!=args.commit:
        raise SystemExit("Checkout does not match the requested commit")
    if git(repo,"status","--porcelain","--untracked-files=no").strip():
        raise SystemExit("Use a clean tracked checkout")
    env={**os.environ,"DO_NOT_TRACK":"1","CODEGRAPH_TELEMETRY":"0"}
    graph=subprocess.run([args.codegraph,"context","--path",str(repo),"--format","json","--max-nodes","12", "--",args.query],
                         env=env, check=True, capture_output=True, timeout=45)
    if len(graph.stdout)>1_000_000:
        raise SystemExit("CodeGraph output exceeds bounds")
    print(pack_graph(repo,args.commit,json.loads(graph.stdout)))


if __name__=="__main__":
    main()
