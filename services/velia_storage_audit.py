"""Static inventory of direct chat-table SQL references; never reads live data.

This report is deliberately a review aid, not a claim of exhaustive SQL
analysis. Unknown references block activation of chat encrypted writes.
"""
import ast
from pathlib import Path
import re

REVIEWED = frozenset({
    "services/velia_chat_service.py", "services/velia_attachment_chat_runtime_patch.py",
    "services/velia_quantum_service.py", "services/velia_flash_service.py",
    "services/velia_attachment_context_service.py", "services/velia_conversation_quality_patch.py",
    "services/velia_chat_latency_runtime_patch.py", "services/velia_chat_streaming_runtime_patch.py",
    "services/velia_agent_chat_runtime_patch.py", "services/velia_developer_chat_runtime_patch.py",
    "services/velia_agent_memory_recall_service.py", "services/velia_conversation_links_service.py",
    "services/velia_background_chat_service.py", "services/velia_conversation_ux_service.py",
    "services/velia_mobile_hardening_service.py", "services/velia_chat_topic_routes.py",
    "services/velia_storage_migration.py", "services/velia_attachment_service.py",
    # Admin aggregates and attachment existence queries do not read content.
    "services/velia_admin_control_service.py", "services/velia_admin_economy_service.py",
    "services/velia_attachment_routing_service.py",
    "services/velia_autoloop_service.py", "services/velia_code_archive_runtime_patch.py",
    "services/velia_images_runtime_patch.py", "services/velia_live_plugins_patch.py",
    "services/velia_videos_runtime_patch.py", "services/velia_videos_service.py",
})
TABLE = re.compile(r"\bvelia_messages\b", re.I)
SQL = re.compile(r"\b(select|insert|update|delete|join|from|alter|create)\b", re.I)


def inventory(root):
    root = Path(root)
    results = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if any(part in {"tests", "test", "vendor", ".git", ".venv", "venv", "node_modules",
                         "__pycache__", "site-packages"} for part in rel.parts):
            continue
        if rel.as_posix() == "services/velia_storage_audit.py":
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if not TABLE.search(source):
            continue
        try:
            parsed = ast.parse(source)
        except SyntaxError:
            results.append((rel.as_posix(), 0))
            continue
        lines = sorted({node.lineno for node in ast.walk(parsed)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and TABLE.search(node.value) and SQL.search(node.value)})
        if lines:
            results.extend((rel.as_posix(), number) for number in lines)
        else:
            results.append((rel.as_posix(), 0))
    return results


def unreviewed(root):
    return sorted({path for path, _ in inventory(root) if path not in REVIEWED})


def main():
    root = Path(__file__).resolve().parents[1]
    findings = inventory(root)
    unknown = sorted({path for path, _ in findings if path not in REVIEWED})
    print("VELYON_STORAGE_SQL_AUDIT direct_files=%d unknown_files=%d" %
          (len({path for path, _ in findings}), len(unknown)), flush=True)
    for path in unknown:
        print("VELYON_STORAGE_SQL_REVIEW_REQUIRED path=" + path, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
