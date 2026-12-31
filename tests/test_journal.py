"""The order record by itself: what it allows, what it forgets and who can read it."""
from __future__ import annotations

from pathlib import Path
import os
import stat
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from base import KIT      # noqa: F401 - puts the package on the path
from fonsuma import journal

A, B = journal.account("fsk_one_12345678", "https://fonsuma.com"), journal.account("fsk_two_12345678", "https://fonsuma.com")


class Record(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "new" / "state"
        self.mine = journal.Journal(self.folder, A)

    def reserve(self, mark="m", since=None, who=None):
        return (who or self.mine).reserve(mark, "lookup", "search jd: Tarnfell", 20, time.time() if since is None else since)

    def test_one_open_order_per_request(self):
        first, new = self.reserve()
        self.assertTrue(new)
        again, new = self.reserve()
        self.assertEqual((again.key, new), (first.key, False))
        self.mine.accepted(first.key, "lk_1")
        self.assertFalse(self.reserve()[1])
        self.assertTrue(self.reserve("another request")[1])
        self.assertTrue(self.reserve(who=journal.Journal(self.folder, B))[1])      # another account

    def test_many_at_once(self):
        won = []

        def go():
            if journal.Journal(self.folder, A).reserve("m", "lookup", "x", 1, time.time())[1]:
                won.append(1)
        threads = [threading.Thread(target=go) for _ in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(won), 1)

    def test_a_result_shown_meanwhile_answers_a_command_that_began_before(self):
        """Another run finished the same request while this one was still quoting. That is one purchase, not two."""
        began = time.time()
        first, _ = self.reserve()
        self.mine.accepted(first.key, "lk_1")
        self.mine.shown("lk_1", 20)
        got, new = self.reserve(since=began)
        self.assertEqual((got.key, got.state, new), (first.key, "shown", False))
        self.assertTrue(self.reserve(since=time.time() + 1)[1])      # a command that begins later buys anew

    def test_a_plan_keeps_its_request_and_its_parts(self):
        order, new = self.mine.reserve("m", "plan", "shop: Tarnfell", 192, time.time(), ("sp_1", '{"keyword": "Tarnfell"}', 1234.5))
        self.mine.accepted("sp_1", "lk_1")
        self.mine.accepted("sp_1", "lk_1", "bt_1")
        self.mine.accepted("sp_1", "lk_1")      # an answer without the second number does not forget it
        kept = self.mine.opened("m")
        self.assertEqual((new, kept.key, kept.body, kept.until, kept.remote, kept.details), (True, "sp_1", '{"keyword": "Tarnfell"}', 1234.5, "lk_1", "bt_1"))
        self.assertEqual([o.key for ref in ("sp_1", "lk_1", "bt_1") for o in self.mine.find(ref)], ["sp_1"] * 3)
        self.mine.shown("lk_1", 5)      # only its search was read
        self.assertTrue(self.mine.opened("m"))
        self.mine.settled("sp_1", "shown", 192)
        self.assertEqual((self.mine.opened("m"), self.mine.last("m").credits), (None, 192))

    def test_refused_and_closed_orders_do_not_block(self):
        for state in ("refused", "closed"):
            order, new = self.reserve()
            self.assertTrue(new)
            self.mine.settled(order.key, state, 0)
        order, new = self.reserve()
        self.mine.unsent(order.key)
        self.assertEqual((new, len(self.mine.all())), (True, 2))

    def test_an_accepted_order_is_never_dropped_as_unsent(self):
        order, _ = self.reserve()
        self.mine.accepted(order.key, "lk_1")
        self.mine.unsent(order.key)
        self.assertEqual(self.mine.opened("m").remote, "lk_1")

    def test_finished_orders_are_forgotten_after_30_days_and_open_ones_never(self):
        with patch("time.time", return_value=time.time() - 31 * 86400):
            old, _ = self.reserve("old")
            self.mine.settled(old.key, "refused", 0)
            open_one, _ = self.reserve("open")
        self.reserve("new")
        self.assertEqual({o.mark for o in self.mine.all()}, {"open", "new"})
        self.assertEqual(self.mine.opened("open").key, open_one.key)

    @unittest.skipIf(os.name == "nt", "file permissions")
    def test_only_the_user_can_read_it(self):
        self.reserve()
        self.assertEqual([stat.S_IMODE(p.stat().st_mode) for p in (self.mine.path, self.folder)], [0o600, 0o700])

    def test_looking_does_not_create_anything(self):
        self.assertEqual((self.mine.all(), self.mine.opened("m"), self.mine.find("fz-123456"), self.folder.exists()), ([], None, [], False))

    def test_the_account_name_is_not_the_hash_a_server_might_keep(self):
        import hashlib
        self.assertNotIn(A, hashlib.sha256(b"fsk_one_12345678").hexdigest())
        self.assertNotEqual(A, journal.account("fsk_one_12345678", "http://127.0.0.1"))

    def test_where_it_is(self):
        self.assertEqual(journal.folder({"FONSUMA_STATE_DIR": "/a/b"}), Path("/a/b"))
        self.assertEqual(journal.folder({"XDG_STATE_HOME": "/x"}), Path("/x/fonsuma"))
        self.assertEqual(journal.folder({}), Path.home() / ".local" / "state" / "fonsuma")
