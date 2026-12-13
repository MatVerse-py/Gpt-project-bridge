import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app import chat_archive_mcp as archive
from app import chat_archive_recovery as recovery


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "projectvault.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_projectvault_db_is_default_shared_store(self):
        with patch.dict(os.environ, {"MATVERSE_CHAT_DB": "", "PROJECTVAULT_DB": str(self.db)}):
            result = archive.ingest(self._write("capture.txt", b"partial text"))
            self.assertEqual(result["kind"], "partial_text")
            self.assertTrue(self.db.exists())

    def _write(self, name, raw):
        path = Path(self.tmp.name) / name
        path.write_bytes(raw)
        return path

    def test_json_import_preserves_original_parent_graph(self):
        export = [{
            "id": "chat-1", "title": "branch test", "current_node": "leaf",
            "mapping": {
                "root": {"parent": None, "message": {"author": {"role": "user"}, "content": {"parts": ["start"]}}},
                "leaf": {"parent": "root", "message": {"author": {"role": "assistant"}, "content": {"parts": ["finish"]}}},
            },
        }]
        path = self._write("conversations.json", json.dumps(export).encode())
        result = archive.ingest(path, self.db)
        self.assertEqual(result["nodes"], 2)
        nodes = archive.query("matverse_chat_nodes", {"source": result["source"], "chat": "chat-1"}, self.db)["items"]
        self.assertEqual({(item["id"], item["parent"]) for item in nodes}, {("root", None), ("leaf", "root")})

    def test_partial_text_is_not_marked_complete(self):
        path = self._write("capture.txt", b"partial source")
        result = archive.ingest(path, self.db)
        self.assertEqual(result["completeness"], "PARTIAL_TEXT_CAPTURE")

    def test_duplicate_source_is_idempotent(self):
        path = self._write("capture.txt", b"same source")
        first = archive.ingest(path, self.db)
        second = archive.ingest(path, self.db)
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])

    def test_read_tools_are_bounded_and_mark_untrusted_content(self):
        path = self._write("capture.txt", b"x" * 100)
        result = archive.ingest(path, self.db)
        chat = f"capture:{result['source']}"
        read = archive.query("matverse_chat_read", {
            "source": result["source"], "chat": chat, "node": "capture", "chars": 10,
        }, self.db)
        self.assertEqual(len(read["text"]), 10)
        self.assertEqual(read["trust"], "UNTRUSTED_ARCHIVE_CONTENT")

    def test_invalid_tool_arguments_fail_closed(self):
        with self.assertRaises(ValueError):
            archive.query("matverse_chat_read", {"source": "x", "chat": "y", "node": "z", "unexpected": True}, self.db)

    def test_real_bridge_launcher_registers_archive_tools(self):
        with patch.dict(os.environ, {"MATVERSE_CHAT_DB": "", "PROJECTVAULT_DB": str(self.db)}):
            try:
                from app import matverse_mcp, agent_mcp
            except ImportError as exc:
                self.skipTest(f"full repository Bridge modules are absent from this isolated patch harness: {exc}")
            archive.ingest(self._write("bridge.txt", b"bridge dispatch test"))
            names = {tool["name"] for tool in agent_mcp.TOOLS}
            self.assertTrue({"matverse_archive_sources", "matverse_chat_list", "matverse_chat_search", "matverse_chat_nodes", "matverse_chat_read"}.issubset(names))
            server = agent_mcp.BridgeMCP()
            server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
            server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
            listed = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            listed_names = {tool["name"] for tool in listed["result"]["tools"]}
            self.assertIn("matverse_chat_read", listed_names)
            result = server.call("matverse_archive_sources", {})
            self.assertEqual(result["items"][0]["kind"], "partial_text")



class RecoveryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "archive.db"
        self.share = "https://chatgpt.com/share/00000000-0000-0000-0000-000000000001"
        self.export = [{
            "id": "synthetic-chat", "title": "Synthetic", "share_url": self.share,
            "current_node": "b", "mapping": {
                k: {"parent": p, "message": {"author": {"role": role}, "content": {"parts": [body]}}}
                for k, p, role, body in [("root", None, "user", "Question"), ("a", "root", "assistant", "A"), ("b", "root", "assistant", "B")]
            },
        }]
        self.source = self.ingest(self.export, "fixture.json")["source"]

    def tearDown(self):
        self.tmp.cleanup()

    def ingest(self, export, name):
        path = Path(self.tmp.name) / name
        path.write_text(json.dumps(export), encoding="utf-8")
        return archive.ingest(path, self.db)

    def recover(self, **kwargs):
        return recovery.recover(self.db, **kwargs)

    def mutate(self, sql):
        import sqlite3
        with closing(sqlite3.connect(self.db)) as db:
            with db:
                db.execute(sql)

    def test_recovery_preserves_all_branches(self):
        result = self.recover(share=self.share)
        self.assertEqual(result["active_path"], ["root", "b"])
        self.assertEqual(result["node_count"], 3)
        self.assertFalse(result["global_completeness_verified"])
        self.assertEqual(result["source_sha256"], self.source)

    def test_recovery_original_id(self):
        self.assertEqual(self.recover(chat="synthetic-chat")["binding"], "ORIGINAL_CHAT_ID")

    def test_recovery_does_not_change_db(self):
        before = self.db.read_bytes()
        self.recover(share=self.share)
        self.assertEqual(before, self.db.read_bytes())

    def test_recovery_mention_not_identity(self):
        other = self.share[:-1] + "2"
        self.export[0]["id"] = "mention-only"
        del self.export[0]["share_url"]
        self.export[0]["mapping"]["a"]["message"]["content"]["parts"] = [other]
        self.ingest(self.export, "mention.json")
        with self.assertRaisesRegex(recovery.Hold, "SHARE_BINDING_NOT_FOUND"):
            self.recover(share=other)

    def test_recovery_ambiguous_source(self):
        self.export[0]["title"] = "Second version"
        self.ingest(self.export, "second.json")
        with self.assertRaisesRegex(recovery.Hold, "AMBIGUOUS"):
            self.recover(share=self.share)
        self.assertEqual(self.recover(share=self.share, source=self.source)["source_sha256"], self.source)

    def test_recovery_missing_node(self):
        self.mutate("DELETE FROM nodes WHERE id='a'")
        with self.assertRaisesRegex(recovery.Hold, "NODE_SET_MISMATCH"):
            self.recover(share=self.share)

    def test_recovery_modified_body(self):
        self.mutate("UPDATE nodes SET body='changed' WHERE id='a'")
        with self.assertRaisesRegex(recovery.Hold, "NODE_BODY_MISMATCH"):
            self.recover(share=self.share)

    def test_recovery_partial_source(self):
        self.mutate("UPDATE sources SET kind='partial_text'")
        with self.assertRaisesRegex(recovery.Hold, "PARTIAL_SOURCE"):
            self.recover(share=self.share)

    def test_recovery_missing_database(self):
        with self.assertRaisesRegex(recovery.Hold, "ARCHIVE_NOT_AVAILABLE"):
            recovery.recover(self.db.parent / "absent.db", share=self.share)

    def test_recovery_cycle(self):
        self.export[0]["id"] = "cycle"
        self.export[0]["mapping"]["root"]["parent"] = "a"
        result = self.ingest(self.export, "cycle.json")
        with self.assertRaisesRegex(recovery.Hold, "CYCLE_IN_GRAPH"):
            self.recover(chat="cycle", source=result["source"])


if __name__ == "__main__":
    unittest.main()
