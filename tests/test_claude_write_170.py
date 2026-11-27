"""Claude new Write & SendUserFile / present_files support tests (synthetic fixtures only)."""
from collections import Counter
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v2"))

import core
import claude_files
import obsidian_export


def _raw_claude_conv(blocks):
    return {
        "uuid": "conv-write-170",
        "name": "Synthetic Write Test",
        "summary": "",
        "created_at": "2026-11-16T10:00:00Z",
        "updated_at": "2026-11-16T10:05:00Z",
        "chat_messages": [
            {
                "uuid": "m-1",
                "sender": "human",
                "created_at": "2026-11-16T10:00:00Z",
                "content": [{"type": "text", "text": "Please draft the report."}],
            },
            {
                "uuid": "m-2",
                "sender": "assistant",
                "created_at": "2026-11-16T10:05:00Z",
                "content": blocks,
            },
        ],
    }


class ClaudeWrite170Tests(unittest.TestCase):
    def test_write_strategy_a_extracts_docs_and_outputs_but_skips_workspace_scripts(self):
        raw = _raw_claude_conv([
            {"type": "text", "text": "Working on it."},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "/home/claude/w/report.md", "content": "# Report\n\nBody"}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "/tmp/claude-0/scratch/notes.txt", "content": "Plain notes"}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "/home/claude/landing/index.html", "content": "<h1>Hi</h1>"}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "/mnt/user-data/outputs/deliverable.py", "content": "print('ok')\n"}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "/home/claude/scripts/helper.py", "content": "x = 1\n"}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "/tmp/claude-0/run.sh", "content": "echo hi\n"}},
            {"type": "tool_use", "name": "SendUserFile", "input": {"files": ["/mnt/user-data/outputs/slides.pptx", "/mnt/user-data/outputs/report.md"]}},
            {"type": "tool_use", "name": "present_files", "input": {"filepaths": ["/mnt/user-data/outputs/summary.md"]}},
        ])
        stats = Counter()
        conv = core.normalize_claude(raw, stats)
        blocks = conv["messages"][1]["blocks"]
        created = [b for b in blocks if b["t"] == "created_file"]
        tools = [b for b in blocks if b["t"] == "tool"]

        self.assertEqual(stats["created_file"], 4)
        self.assertEqual(
            [b["path"] for b in created],
            [
                "/home/claude/w/report.md",
                "/tmp/claude-0/scratch/notes.txt",
                "/home/claude/landing/index.html",
                "/mnt/user-data/outputs/deliverable.py",
            ],
        )
        self.assertEqual(created[0]["file_text"], "# Report\n\nBody")
        self.assertEqual(
            [b["name"] for b in tools],
            [
                "Write",
                "Write",
                "SendUserFile · slides.pptx, report.md",
                "present_files · summary.md",
            ],
        )

        # Annotate & export cleanly to Obsidian Markdown snapshot.
        lib = core.Archive([conv])
        writes = core.annotate_attachments(lib)
        self.assertEqual(len(writes), 4)
        self.assertTrue(all(b.get("saved") in writes for b in created))
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "export"
            result = obsidian_export.export_library(lib, out_dir)
            self.assertEqual(result["attachments"], 4)

    def test_reimport_enriches_legacy_bare_write_and_is_idempotent(self):
        raw = _raw_claude_conv([
            {"type": "text", "text": "Done."},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "/home/claude/w/draft.md", "content": "# Draft"}},
            {"type": "tool_use", "name": "SendUserFile", "input": {"files": ["/mnt/user-data/outputs/deck.pptx"]}},
        ])
        new_conv = core.normalize_claude(raw, Counter())

        # Simulate a conversation already imported before 1.7.0-rc5 (bare Write & SendUserFile).
        old_conv = {
            "source": "claude",
            "uuid": new_conv["uuid"],
            "name": new_conv["name"],
            "summary": "",
            "created_at": new_conv["created_at"],
            "updated_at": new_conv["updated_at"],
            "messages": [
                new_conv["messages"][0],
                {
                    "sender": "assistant",
                    "created_at": "2026-11-16T10:05:00Z",
                    "blocks": [
                        {"t": "text", "text": "Done."},
                        {"t": "tool", "name": "Write"},
                        {"t": "tool", "name": "SendUserFile"},
                    ],
                },
            ],
        }

        self.assertTrue(claude_files.can_enrich(new_conv, old_conv))
        merged, stats = core.merge_into_library([new_conv], core.Archive([old_conv]))
        self.assertEqual(stats, {"added": 0, "updated": 1, "skipped": 0})
        core.annotate_attachments(merged)
        self.assertEqual(merged[0]["messages"][1]["blocks"][1]["t"], "created_file")
        self.assertTrue(merged[0]["messages"][1]["blocks"][1].get("saved"))

        # Second re-import of the exact same backup must be idempotent (0 updates).
        again = core.normalize_claude(raw, Counter())
        self.assertFalse(claude_files.can_enrich(again, merged[0]))
        merged2, stats2 = core.merge_into_library([again], merged)
        self.assertEqual(stats2, {"added": 0, "updated": 0, "skipped": 1})


if __name__ == "__main__":
    unittest.main()
