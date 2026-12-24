"""Static inventory of direct chat-table SQL references; never reads live data.

This report is deliberately a review aid, not a claim of exhaustive SQL
analysis. Unknown references block activation of chat encrypted writes.
"""
import ast
import hashlib
from pathlib import Path
import re

REVIEWED = frozenset({
    "services/velia_nutrition_service.py",
    # Vision follow-up SQL selects only owner-scoped attachment metadata and
    # encrypted extraction; writes use an owner-scoped compare-and-swap.
    "services/velia_shared_vision.py",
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
# Owner dashboard review: only static metadata counts, date-bounded aggregates,
# model telemetry and allowlisted error categories. No message body or ciphertext
# is selected, decoded, or modified. Any change requires another explicit review.
REVIEWED_OWNER_AGGREGATES = {
    # Credit admission recovery reads only request IDs and terminal error status.
    # BYOK changes use only wallet ledger metadata; the existing chat join is unchanged.
    # Owner console BYOK change is display labeling only, not SQL.
    "services/velia_credit_chat.py": "f95cff02054c0253bb504e49224c8c58f0f5e0a2f5763c43327da5231131e91c",
    "services/velia_owner_console.py": "091d67d659baf73868b55a5de3120072ec1286660e65f75710c489923ca80559",
    "services/velia_owner_charts.py": "68f11e12d4dea6401ec3b5c8c64ff3dec8b3370e10a0d07be05d97f7635a9ce0",
    "services/velia_owner_diagnostics.py": "e87fb34a6c5d25f9774d384d2b00856d718b721f6aabbd0bb326c0acd3019497",
}

TABLE = re.compile(r"\bvelia_messages\b", re.I)
SQL = re.compile(r"\b(select|insert|update|delete|join|from|alter|create)\b", re.I)


def inventory(root, table_pattern=TABLE):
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
        if not table_pattern.search(source):
            continue
        try:
            parsed = ast.parse(source)
        except SyntaxError:
            results.append((rel.as_posix(), 0))
            continue
        lines = sorted({node.lineno for node in ast.walk(parsed)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and table_pattern.search(node.value) and SQL.search(node.value)})
        if lines:
            results.extend((rel.as_posix(), number) for number in lines)
        else:
            results.append((rel.as_posix(), 0))
    return results


def unreviewed(root):
    root = Path(root)
    unknown = set()
    for path, _ in inventory(root):
        if path in REVIEWED:
            continue
        expected = REVIEWED_OWNER_AGGREGATES.get(path)
        if expected is not None:
            try:
                if hashlib.sha256((root / path).read_bytes()).hexdigest() == expected:
                    continue
            except OSError:
                pass
        unknown.add(path)
    return sorted(unknown)


def main():
    root = Path(__file__).resolve().parents[1]
    findings = inventory(root)
    unknown = unreviewed(root)
    print("VELYON_STORAGE_SQL_AUDIT direct_files=%d unknown_files=%d" %
          (len({path for path, _ in findings}), len(unknown)), flush=True)
    for path in unknown:
        print("VELYON_STORAGE_SQL_REVIEW_REQUIRED path=" + path, flush=True)
    # Separate inventory for the next rollout: title readers may live outside
    # the message-table consumer list. Only source paths, never SQL or data.
    for table in ("velia_conversations", "velia_background_chat", "velia_conversation_shares", "velia_chat_family_team"):
        paths = sorted({path for path, _ in inventory(root, re.compile(r"\b" + table + r"\b", re.I))})
        print("VELYON_STORAGE_AUX_AUDIT table=%s files=%d" % (table, len(paths)), flush=True)
        for path in paths:
            print("VELYON_STORAGE_AUX_REFERENCE table=%s path=%s" % (table, path), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
