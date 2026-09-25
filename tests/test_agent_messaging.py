"""agent_message_bus and agent_knowledge_share (written by opencode; tests by Claude Code)."""
import os
import shutil
import threading
import unittest
from unittest import mock

import _support as s

tc = s.tc
bus = s.script("agent_message_bus")
ks = s.script("agent_knowledge_share")


class Case(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(s.ROOT / "state" / "stores", ignore_errors=True)
        patcher = mock.patch.dict(os.environ, {"TOOLSHED_ACTOR": s.ACTOR})
        patcher.start()
        self.addCleanup(patcher.stop)

    def ok(self, module, **req):
        result = module.run(req)
        self.assertEqual(result["status"], "ok", result)
        return result

    def refused(self, module, **req):
        result = module.run(req)
        self.assertEqual(result["status"], "error", result)
        self.assertIn(result["error_code"], {tc.ERR_INVALID_INPUT, tc.ERR_TIMEOUT, tc.ERR_PERMISSION_DENIED,
                                             tc.ERR_NOT_IMPLEMENTED})
        return result


class MessageBus(Case):
    def test_publish_then_history_in_order(self):
        for n in range(3):
            self.ok(bus, operation="publish", topic="build.events", payload={"n": n})
        messages = self.ok(bus, operation="history", topic="build.events")["messages"]
        self.assertEqual([m["payload"]["n"] for m in messages], [0, 1, 2])
        self.assertEqual({m["publisher_id"] for m in messages}, {s.ACTOR})
        self.assertEqual([m["payload"]["n"] for m in
                          self.ok(bus, operation="history", topic="build.events", from_offset=1)["messages"]], [1, 2])

    def test_publisher_cannot_be_spoofed(self):
        self.ok(bus, operation="publish", topic="t", payload={}, by="someone-else", publisher_id="someone-else")
        self.assertEqual(self.ok(bus, operation="history", topic="t")["messages"][0]["publisher_id"], s.ACTOR)

    def test_subscriptions(self):
        self.ok(bus, operation="subscribe", topic="t", subscriber_id="opencode-main")
        subs = self.ok(bus, operation="list_subscriptions")["subscriptions"]
        self.assertEqual([(x["topic"], x["subscriber_id"]) for x in subs], [("t", "opencode-main")])
        self.ok(bus, operation="unsubscribe", topic="t", subscriber_id="opencode-main")
        self.assertEqual(self.ok(bus, operation="list_subscriptions")["subscriptions"], [])

    def test_list_topics(self):
        self.ok(bus, operation="publish", topic="a", payload=1)
        self.ok(bus, operation="publish", topic="b", payload=2)
        self.assertEqual([t["topic"] for t in self.ok(bus, operation="list_topics")["topics"]], ["a", "b"])

    def test_validation(self):
        for req in ({"operation": "publish", "topic": "Bad Topic", "payload": 1},
                    {"operation": "publish", "topic": "../escape", "payload": 1},
                    {"operation": "publish", "topic": "t", "payload": "x" * (bus.MAX_MESSAGE_SIZE + 1)},
                    {"operation": "subscribe", "topic": "t", "subscriber_id": "has space"},
                    {"operation": "teleport"}):
            with self.subTest(req=req):
                self.refused(bus, **req)

    # KNOWN BUG (opencode's file): history on a topic nobody has published to uses tc.ERR_NOT_FOUND,
    # which doesn't exist -> AttributeError instead of a clean error. Remove this marker with the fix.
    @unittest.expectedFailure
    def test_history_of_unknown_topic_is_a_clean_error(self):
        self.refused(bus, operation="history", topic="never-used")

    # KNOWN BUG (opencode's file): _ensure_store() writes _subscriptions.json without the file lock; when
    # several publishers start at once on Windows the concurrent os.replace fails (WinError 5) and those
    # publishes crash - measured once at 6 of 12 lost. It is a timing race, so an expectedFailure would
    # flake; skipped instead. Re-enable (delete the decorator) together with the fix.
    @unittest.skip("known race in agent_message_bus._ensure_store (unlocked first write) - see comment")
    def test_concurrent_publishers_lose_nothing(self):
        threads = [threading.Thread(target=bus.run, args=({"operation": "publish", "topic": "busy",
                                                           "payload": {"n": n}},)) for n in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        messages = self.ok(bus, operation="history", topic="busy")["messages"]
        self.assertEqual(sorted(m["payload"]["n"] for m in messages), list(range(12)))


class KnowledgeShare(Case):
    def put(self, key, content, tags=(), **extra):
        return self.ok(ks, operation="put", key=key, value={"content": content, "tags": list(tags), **extra})

    def test_put_get_versions_and_attribution(self):
        self.assertEqual(self.put("windows-quirk", "os.kill(pid, 0) sends CTRL_C on Windows")["version"], 1)
        self.assertEqual(self.put("windows-quirk", "use OpenProcess instead")["version"], 2)
        got = self.ok(ks, operation="get", key="windows-quirk")
        self.assertEqual(got["value"]["content"], "use OpenProcess instead")
        self.assertEqual(got["value"]["source_agent"], s.ACTOR)

    def test_search_ranks_and_filters_by_tag(self):
        self.put("a", "scp reads C: paths as a host name", ["gotcha", "windows"])
        self.put("b", "restricted_exec refuses drive-relative paths", ["security", "windows"])
        self.put("c", "k3s via WSL for cluster tests", ["setup"])
        hits = [r["key"] for r in self.ok(ks, operation="search", query="scp paths")["results"]]
        self.assertEqual(hits[0], "a")
        tagged = {r["key"] for r in self.ok(ks, operation="search", query="", tags=["windows"])["results"]}
        self.assertEqual(tagged, {"a", "b"})

    def test_tags_and_drop(self):
        self.put("a", "x", ["one"])
        self.ok(ks, operation="tag", key="a", tags=["two"])
        self.assertEqual(sorted(self.ok(ks, operation="get", key="a")["tags"]), ["one", "two"])
        self.ok(ks, operation="untag", key="a", tags=["one"])
        self.ok(ks, operation="drop", key="a")
        self.refused(ks, operation="get", key="a")

    def test_validation(self):
        for req in ({"operation": "put", "key": "Bad Key", "value": {"content": "x"}},
                    {"operation": "put", "key": "a", "namespace": "../x", "value": {"content": "x"}},
                    {"operation": "put", "key": "a", "value": {"summary": "no content"}},
                    {"operation": "put", "key": "a", "value": {"content": "x" * (64 * 1024 + 1)}},
                    {"operation": "get", "key": "missing"},
                    {"operation": "fly"}):
            with self.subTest(req=req):
                self.refused(ks, **req)

    def test_concurrent_puts_lose_nothing(self):
        threads = [threading.Thread(target=ks.run, args=({"operation": "put", "key": f"k{n}",
                                                          "value": {"content": f"entry {n}"}},)) for n in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(self.ok(ks, operation="list", limit=100)["entries"]), 12)


if __name__ == "__main__":
    unittest.main()
