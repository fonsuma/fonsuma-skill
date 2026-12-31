"""One request is paid for once, whatever happens to the connection or to the program."""
from __future__ import annotations

import os
import signal
import sqlite3
import subprocess
import sys
import unittest

from base import ALPHA, BETA, RUN, Case

SEARCH = ("run", "search", "Tarnfell 保温杯", "--marketplaces", "jd")
YES = ("--yes", "--max-credits", "20")


class Buying(Case):
    def test_quote_then_run(self):
        quoted = self.cli("quote", *SEARCH[1:])
        self.assertEqual((quoted.code, quoted.data["credits"]["quoted"], quoted.data["result"]["marketplaces"]), (0, 20, ["jd"]))
        self.assertEqual(self.stub.orders, [])

        at_arrival = []
        self.stub.on_order = lambda head, body: at_arrival.append([(r["key"], r["state"], r["remote"]) for r in self.record()])
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, len(done.data["result"]["items"])), (0, "finished", 10))
        self.assertEqual(done.data["credits"], {"approved": 20, "used": 20, "left": 4980})
        (head, body), = self.posts("/v1/search")
        self.assertEqual((body["max_credits"], body["quote_id"] in self.stub.quotes, body["keyword"], body["marketplaces"]), (20, True, "Tarnfell 保温杯", ["jd"]))
        self.assertEqual((head["idempotency-key"], head["prefer"]), (done.data["order"], "wait=10"))
        self.assertEqual(at_arrival, [[(done.data["order"], "sent", None)]], "the order number was not on disk before the request arrived")
        self.assertEqual([r["state"] for r in self.record()], ["shown"])

    def test_without_a_yes_nothing_is_bought(self):
        done = self.cli(*SEARCH)
        self.assertEqual((done.code, done.state, done.data["credits"]["quoted"]), (3, "approval_needed", 20))
        self.assertEqual(self.stub.orders + self.record(), [])
        self.assertEqual(done.data["next"], ["fonsuma run search 'Tarnfell 保温杯' --marketplaces jd --json --yes --max-credits 20"])
        shown = self.text(*SEARCH)
        self.assertEqual((shown.code, shown.out), (3, ""))
        for words in ("up to 20 credits ($0.02)", "5,000 credits", "Nothing was run", "--yes --max-credits 20"):
            self.assertIn(words, shown.err)

    def test_yes_needs_a_limit(self):
        done = self.cli(*SEARCH, "--yes")
        self.assertEqual((done.code, done.state), (2, "not_understood"))
        self.assertEqual(self.stub.log, [])
        for wrong in (("--max-credits", "-1"), ("--max-credits", "20", "--max-credits", "2000"), ("--max-credits", "lots"), ("--max-credit", "20")):
            self.assertEqual(self.cli(*SEARCH, "--yes", *wrong).code, 2, wrong)
        self.assertEqual(self.stub.orders, [])

    def test_budget_too_low(self):
        done = self.cli(*SEARCH, "--yes", "--max-credits", "19")
        self.assertEqual((done.code, done.state), (3, "over_limit"))
        self.assertIn("20", done.data["message"])
        self.assertEqual((self.posts("/v1/search"), self.record()), ([], []))

    def test_price_that_rises_after_the_quote_is_not_paid(self):
        """The quote is honored at its price. Without it, Fonsuma's own check of max_credits stops the order."""
        self.stub.fault("POST /v1/search", "refuse", status=400, code="budget_too_low", message="This can cost up to 45 credits, which is above the max_credits you set (20).")
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, done.data["error"]["code"]), (3, "closed", "budget_too_low"))
        self.assertEqual((self.stub.orders, [r["state"] for r in self.record()]), ([], ["refused"]))
        self.assertEqual(self.cli(*SEARCH, *YES).code, 0)      # and it does not block the next attempt
        self.assertEqual(len(self.stub.orders), 1)

    def test_a_marketplace_that_comes_back_after_the_quote(self):
        """It would cost more than was approved. Nothing is bought, and the next quote includes it."""
        self.stub.paused.add(("taobao", "search"))
        real = self.stub.quote
        self.stub.quote = lambda *a: (real(*a), self.stub.paused.clear())[0]
        both = ("run", "search", "Tarnfell", "--marketplaces", "jd,taobao", "--yes", "--max-credits", "100")
        done = self.cli(*both)
        self.assertEqual((done.code, done.state, done.data["error"]["code"], self.stub.orders, [r["state"] for r in self.record()]), (3, "closed", "quote_changed", [], ["refused"]))
        self.assertIn("73", done.data["message"])
        self.assertEqual(self.cli(*both).data["credits"]["used"], 73)

    def test_quote_that_expired_while_waiting(self):
        self.stub.quote_life = -1
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.data["error"]["code"], self.stub.orders), (3, "quote_expired", []))

    def test_what_fonsuma_refuses_is_said_plainly(self):
        self.stub.credits["alpha"] = 5
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, done.data["error"]["code"]), (4, "refused", "not_enough_credits"))
        self.assertEqual(self.posts("/v1/search"), [])      # the quote already said so
        self.stub.credits["alpha"] = 5000
        self.stub.limits[ALPHA] = {"daily_left": 3}
        self.assertEqual(self.cli(*SEARCH, *YES).data["error"]["code"], "daily_limit")
        self.stub.limits[ALPHA] = {"marketplaces": ["taobao"]}
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.data["error"]["code"]), (4, "marketplace_not_allowed"))
        self.stub.limits.clear()
        self.stub.paused.add(("jd", "search"))
        self.assertEqual(self.cli(*SEARCH, *YES).data["error"]["code"], "temporarily_unavailable")
        self.assertEqual(self.cli(*SEARCH, *YES, key=None).code, 4)
        self.assertEqual(self.cli(*SEARCH, *YES, key="fsk_test_unknown_000000").data["error"]["code"], "bad_key")
        self.assertEqual(self.stub.orders, [])

    def test_buying_again_on_purpose_is_a_new_order(self):
        first, second = self.cli(*SEARCH, *YES), self.cli(*SEARCH, *YES)
        self.assertEqual((first.code, second.code, len(self.stub.orders)), (0, 0, 2))
        self.assertNotEqual(first.data["order"], second.data["order"])
        self.assertIn("bought_before", [m["code"] for m in second.data["messages"]])

    def test_nothing_found_costs_nothing(self):
        for word, code in (("Tarnfell nothing", None), ("Tarnfell noanswer", "no_answer")):
            done = self.cli("run", "search", word, "--marketplaces", "jd", *YES)
            self.assertEqual((done.code, done.state, done.data["credits"]["used"], (done.data.get("error") or {}).get("code")), (5, "nothing_found", 0, code))
        self.assertEqual(self.stub.credits["alpha"], 5000)

    def test_a_marketplace_that_is_paused_is_named_before_and_after(self):
        self.stub.paused.add(("pinduoduo", "search"))
        args = ("run", "search", "Tarnfell", "--marketplaces", "jd,pinduoduo")
        self.assertIn("Pinduoduo (not looked up, not charged)", self.text(*args).err)
        done = self.cli(*args, *YES)
        self.assertEqual((done.code, done.state, done.data["credits"]["used"]), (6, "incomplete", 20))
        self.assertIn(("unavailable", "pinduoduo"), [(n["code"], n.get("marketplace")) for n in done.data["notes"]])


class Lost(Case):
    def test_lost_reply_is_found_again_by_the_same_run(self):
        self.stub.fault("POST /v1/search", "drop_reply")
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, len(self.stub.orders), self.stub.credits["alpha"]), (0, "finished", 1, 4980))
        self.assertIn("checking", [m["code"] for m in done.data["messages"]])
        self.assertIn("GET /v1/requests", self.calls())

    def test_lost_reply_then_resume(self):
        """The reply is lost and Fonsuma cannot be reached for a while. Resume finds exactly the one order."""
        self.stub.fault("POST /v1/search", "drop_reply")
        self.stub.fault("GET /v1/requests", "lose", times=5)
        lost = self.cli(*SEARCH, *YES)
        self.assertEqual((lost.code, lost.state), (8, "unconfirmed"))
        order = lost.data["order"]
        self.assertEqual(lost.data["next"], [f"fonsuma resume {order}", f"fonsuma cancel {order}"])
        found = self.cli("resume")
        self.assertEqual((found.code, found.state, found.data["order"], found.data["credits"]["used"], len(found.data["result"]["items"])), (0, "finished", order, 20, 10))
        self.assertEqual((self.stub.orders, self.stub.credits["alpha"]), ([found.data["lookup_id"]], 4980))
        self.assertEqual(self.cli("resume").data["state"], "finished")      # nothing left to resume
        self.assertEqual(len(self.posts("/v1/search")), 1)

    def test_lost_reply_then_the_same_command(self):
        self.stub.fault("POST /v1/search", "drop_reply")
        self.stub.fault("GET /v1/requests", "lose", times=5)
        lost = self.cli(*SEARCH, *YES)
        # Spacing and the order of marketplaces do not make it another request.
        again = self.cli("run", "search", " Tarnfell  保温杯", "--marketplaces", "jd", *YES)
        self.assertEqual((again.code, again.data["order"], len(self.stub.orders), len(self.posts("/v1/search"))), (0, lost.data["order"], 1, 1))
        self.assertEqual([m["code"] for m in again.data["messages"]], ["other_site", "earlier_order", "earlier_accepted"])

    def test_an_error_page_from_a_gateway_is_not_a_no(self):
        self.stub.fault("POST /v1/search", "gateway")
        self.assertEqual((self.cli(*SEARCH, *YES).code, len(self.stub.orders)), (0, 1))
        self.stub.fault("POST /v1/search", "refuse", status=500, code="internal_error")
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, len(self.stub.orders)), (8, 1))

    def test_fonsuma_is_not_sure_itself(self):
        """503 not_confirmed: its database did not answer in time. The order may or may not be there, so it is looked for."""
        self.stub.fault("POST /v1/search", "unsure", status=503, code="not_confirmed")
        self.assertEqual((self.cli(*SEARCH, *YES).code, len(self.stub.orders)), (0, 1))
        self.stub.fault("POST /v1/search", "refuse", status=503, code="not_confirmed")
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, len(self.stub.orders)), (8, "unconfirmed", 1))

    def test_not_received_is_no_proof_until_it_is_closed(self):
        self.stub.fault("POST /v1/search", "lose")
        lost = self.cli(*SEARCH, *YES)
        self.assertEqual((lost.code, self.stub.orders), (8, []))
        order = lost.data["order"]
        for command in ("resume", "find"):      # neither may call it bought, or not bought
            asked = self.cli(command, order)
            self.assertEqual((asked.code, asked.state), (8, "unconfirmed"), command)
        self.assertNotIn("DELETE /v1/requests", self.calls())
        self.stub.log.clear()
        again = self.cli(*SEARCH, *YES)      # closes the first number, and only then starts a new one
        calls = self.calls()
        self.assertLess(calls.index("DELETE /v1/requests"), calls.index("POST /v1/search"))
        self.assertEqual((again.code, len(self.stub.orders)), (0, 1))
        self.assertNotEqual(again.data["order"], order)
        self.assertEqual(sorted(r["state"] for r in self.record()), ["closed", "shown"])

    def test_late_submission_after_close(self):
        """The request is stuck on the way. The customer gives up, closes it, and it arrives afterwards."""
        self.stub.fault("POST /v1/search", "hold")
        lost = self.cli(*SEARCH, *YES, "--timeout", "0.6")
        self.assertEqual((lost.code, lost.state, self.stub.orders), (8, "unconfirmed", []))
        closed = self.cli("cancel", lost.data["order"])
        self.assertEqual((closed.code, closed.data["credits"]), (0, {"used": 0}))
        self.stub.release()
        self.wait_for(lambda: self.stub.late)
        self.assertEqual((self.stub.late, self.stub.orders, self.stub.credits["alpha"]), ([409], [], 5000))
        self.assertEqual(self.cli("find", lost.data["order"]).state, "closed")
        self.assertEqual(self.cli("resume", lost.data["order"]).code, 3)

    def test_late_submission_before_close(self):
        """It arrives before the customer gives up. Closing then reports the order instead of hiding it."""
        self.stub.fault("POST /v1/search", "hold")
        lost = self.cli(*SEARCH, *YES, "--timeout", "0.6")
        self.stub.release()
        self.wait_for(lambda: self.stub.late)
        done = self.cli("cancel", lost.data["order"])
        self.assertEqual((done.code, done.state, done.data["lookup_id"]), (4, "refused", self.stub.orders[0]))
        self.assertEqual(self.cli("resume").data["lookup_id"], self.stub.orders[0])

    def test_killed_after_sending(self):
        self.stub.fault("POST /v1/search", "hold")
        p = self.start(*SEARCH, *YES)
        self.assertTrue(self.stub.reached.wait(20))
        p.send_signal(signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
        p.wait(10)
        self.assertEqual([r["state"] for r in self.record()], ["sent"])
        self.stub.release()
        self.wait_for(lambda: self.stub.orders)
        again = self.cli(*SEARCH, *YES)
        self.assertEqual((again.code, len(self.stub.orders), len(self.posts("/v1/search")), self.stub.credits["alpha"]), (0, 1, 1, 4980))

    def test_stopped_with_ctrl_c(self):
        if os.name == "nt":
            self.skipTest("signals")
        self.stub.polls = 10 ** 6
        p = self.start(*SEARCH, *YES)
        self.assertTrue(self.stub.reached.wait(20))
        self.wait_for(lambda: [r["state"] for r in self.record()] == ["accepted"])
        p.send_signal(signal.SIGINT)
        out, err = p.communicate(timeout=20)
        self.assertEqual((p.returncode, err), (130, ""))
        self.assertIn(self.record()[0]["key"], out)
        self.stub.lookups[self.stub.orders[0]]["polls"] = 1
        self.assertEqual((self.cli("resume").code, len(self.stub.orders)), (0, 1))

    def test_two_terminals_buy_once(self):
        self.stub.polls = 6
        both = [self.start(*SEARCH, *YES) for _ in range(2)]
        ends = [p.communicate(timeout=50) for p in both]
        self.assertEqual([p.returncode for p in both], [0, 0], ends)
        self.assertEqual((len(self.stub.orders), self.stub.credits["alpha"]), (1, 4980))

    def test_no_connection_leaves_no_order(self):
        self.stub.stop()
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, self.record()), (9, "offline", []))

    def test_connection_lost_between_quote_and_order(self):
        """Nothing left this computer, so there is nothing to recover and nothing blocks the next attempt."""
        code = ("import sys; sys.argv=['x',*sys.argv[1:]]; sys.path.insert(0, sys.argv.pop(1)); from fonsuma import client, cli; client.pause=lambda s: None\n"
                "real = client.Client.call\n"
                "def call(self, method, path, *a, **k):\n"
                "    if path == '/v1/search': raise client.NotSent('ConnectionRefusedError')\n"
                "    return real(self, method, path, *a, **k)\n"
                "client.Client.call = call\nraise SystemExit(cli.main())")
        from base import SRC
        p = subprocess.run([sys.executable, "-IB", "-c", code, str(SRC), *SEARCH, *YES, "--json"], env=self.env(), capture_output=True, text=True, timeout=60)
        self.assertEqual((p.returncode, self.record(), self.stub.orders), (9, [], []), p.stdout + p.stderr)

    def test_output_that_nobody_read_can_be_had_again(self):
        """The result was bought, but the program it was piped into had gone. The same command shows it, free."""
        if os.name == "nt":
            self.skipTest("pipes")
        read, write = os.pipe()
        os.close(read)
        p = subprocess.run([*RUN, *SEARCH, *YES], env=self.env(), stdin=subprocess.DEVNULL, stdout=write, stderr=subprocess.PIPE, timeout=60)
        os.close(write)
        self.assertEqual((p.returncode, [r["state"] for r in self.record()]), (141, ["accepted"]), p.stderr)
        again = self.cli(*SEARCH, *YES)
        self.assertEqual((again.code, len(self.stub.orders), len(again.data["result"]["items"])), (0, 1, 10))

    def test_being_offline_is_not_an_answer_about_an_open_order(self):
        """Nobody may read "offline, nothing was bought" here and order the same thing somewhere else."""
        self.stub.fault("POST /v1/search", "drop_reply")
        self.stub.fault("GET /v1/requests", "lose", times=5)
        order = self.cli(*SEARCH, *YES).data["order"]
        self.stub.stop()
        for args in ((*SEARCH, *YES), ("resume",), ("resume", order), ("find", order), ("cancel", order), ("get", order), ("status", order), ("export", order)):
            done = self.cli(*args)
            self.assertEqual((done.code, done.state, done.data["order"]), (8, "unconfirmed", order), args)
            self.assertNotIn("othing was bought", done.data["message"])
            self.assertIn(f"fonsuma resume {order}", done.data["next"])

    def test_a_plain_not_found_does_not_answer_the_question_either(self):
        """A server version without /v1/requests says 404 not_found. Only not_received is about the order, and even that is no proof."""
        self.stub.fault("POST /v1/search", "drop_reply")
        self.stub.fault("(GET|DELETE) /v1/requests", "refuse", times=99, status=404, code="not_found", message="Not found.")
        order = self.cli(*SEARCH, *YES).data["order"]
        for args in ((*SEARCH, *YES), ("resume",), ("find", order), ("cancel", order)):
            done = self.cli(*args)
            self.assertEqual((done.code, done.state), (8, "unconfirmed"), args)
        self.assertEqual((len(self.stub.orders), [r["state"] for r in self.record()]), (1, ["sent"]))
        self.stub.faults.clear()
        self.assertEqual((self.cli("resume").code, len(self.stub.orders)), (0, 1))

    def test_a_record_that_breaks_after_the_order_does_not_hide_the_result(self):
        if os.name == "nt" or os.geteuid() == 0:
            self.skipTest("file permissions")
        folder = self.home / "state"
        self.stub.on_order = lambda *_: ((folder / "orders.sqlite3").chmod(0o400), folder.chmod(0o500))
        self.addCleanup(folder.chmod, 0o700)
        done = self.cli(*SEARCH, *YES, stderr=True)
        self.assertEqual((done.code, len(done.data["result"]["items"]), done.data["credits"]["used"]), (0, 10, 20))
        self.assertIn("record_lost", [m["code"] for m in done.data["messages"]])
        self.assertIn(done.data["order"], done.err)
        folder.chmod(0o700)
        (folder / "orders.sqlite3").chmod(0o600)
        self.stub.on_order = None
        again = self.cli(*SEARCH, *YES)      # the record still says "sent", so this asks and finds the same order
        self.assertEqual((again.code, again.data["order"], len(self.stub.orders)), (0, done.data["order"], 1))

    def test_a_key_that_ends_while_waiting(self):
        """The lookup was bought. That must not be called refused, which would sound as if nothing had been."""
        self.stub.polls = 10 ** 6
        self.stub.fault("GET /v1/lookups/.*", "refuse", times=99, status=401, code="key_expired", message="This key reached the end date set for it.")
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, done.data["error"]["code"]), (7, "running", "key_expired"))
        self.assertIn("end date", done.data["message"])
        later = self.cli("resume")      # here nothing is bought, and the key is the whole story
        self.assertEqual((later.code, later.data["error"]["code"], later.data["next"]), (4, "key_expired", [f"fonsuma resume {done.data['order']}"]))

    def test_an_open_order_is_mentioned_before_a_slightly_different_one(self):
        self.stub.polls = 10 ** 6
        first = self.cli(*SEARCH, *YES, "--wait", "0")
        other = self.cli(*SEARCH, "--limit", "20")
        self.assertEqual(other.state, "approval_needed")
        self.assertIn(first.data["order"], [m["text"] for m in other.data["messages"] if m["code"] == "others_open"][0])

    def test_no_record_no_order(self):
        (self.home / "state").write_text("a file where the folder should be")
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, self.stub.orders), (2, []))
        self.assertIn("orders.sqlite3", done.data["message"])

    def test_a_record_from_a_later_version_is_left_alone(self):
        self.cli(*SEARCH, *YES)
        path = self.home / "state" / "orders.sqlite3"
        with sqlite3.connect(str(path)) as db:
            db.execute("PRAGMA user_version=9")
        db.close()
        self.assertEqual((self.cli(*SEARCH, *YES).code, len(self.stub.orders)), (2, 1))

    def test_a_new_key_of_the_same_account_finds_the_order(self):
        self.stub.fault("POST /v1/search", "drop_reply")
        self.stub.fault("GET /v1/requests", "lose", times=5)
        self.assertEqual(self.cli(*SEARCH, *YES).code, 8)
        self.stub.accounts[BETA] = "alpha"      # the key was replaced
        done = self.cli(*SEARCH, *YES, key=BETA)
        self.assertEqual((done.code, len(self.stub.orders)), (0, 1))

    def test_another_account_has_its_own_orders(self):
        self.stub.fault("POST /v1/search", "lose")
        self.assertEqual(self.cli(*SEARCH, *YES).code, 8)
        done = self.cli(*SEARCH, *YES, key=BETA)
        self.assertEqual((done.code, self.stub.credits), (0, {"alpha": 5000, "beta": 4980}))
        self.assertIn("other_key", [m["code"] for m in done.data["messages"]])
        self.assertNotIn("DELETE /v1/requests", self.calls())      # closing it here would prove nothing about the other account

    def wait_for(self, what, seconds=20):
        import time
        end = time.time() + seconds
        while time.time() < end:
            if what():
                return
            time.sleep(0.02)
        self.fail("waited in vain")


class Deleted(Case):
    """The customer had the records at Fonsuma deleted. An order that was handled may have been charged, and its result is
    gone. That is not "closed, nothing was charged", and it is no reason to buy the same thing again without being told to."""

    def unanswered(self):
        """Taken and charged, but no answer came back."""
        self.stub.fault("POST /v1/search", "drop_reply")
        self.stub.fault("GET /v1/requests", "lose", times=5)
        lost = self.cli(*SEARCH, *YES)
        self.assertEqual((lost.code, self.stub.credits["alpha"]), (8, 4980))
        return lost.data["order"]

    def check(self, done, order):
        self.assertEqual((done.code, done.state, len(self.stub.orders)), (8, "deleted", 1), done.data)
        self.assertEqual(done.data["next"], [f"fonsuma cancel {order}"])
        self.assertIn("may have been charged", done.data["message"])
        self.assertNotRegex(done.data["message"], "othing was charged|not charged")

    def test_nothing_is_bought_in_its_place(self):
        order = self.unanswered()
        self.stub.forget()
        for args in ((*SEARCH, *YES), (*SEARCH, *YES), ("resume",), ("resume", order), ("find", order), ("get", order), ("status", order), ("export", order), ("missing", order)):
            self.check(self.cli(*args), order)
        self.assertEqual([r["state"] for r in self.record()], ["sent"])

    def test_giving_it_up_makes_room_for_a_new_purchase(self):
        """Closing would answer "closed" here as well, as if nothing had happened. So it is asked about first."""
        order = self.unanswered()
        self.stub.forget()
        done = self.cli("cancel", order)
        self.assertEqual((done.code, [r["state"] for r in self.record()]), (0, ["deleted"]))
        self.assertNotIn("DELETE /v1/requests", self.calls())
        shown = self.text("cancel", order)
        self.assertNotRegex(shown.out + shown.err + done.out, "othing was charged|not charged")
        self.assertIn("record deleted", self.text("find").out)
        self.assertEqual((self.cli(*SEARCH, *YES).code, len(self.stub.orders)), (0, 2))

    def test_an_accepted_result_that_nobody_saw(self):
        self.stub.polls = 10 ** 6
        order = self.cli(*SEARCH, *YES, "--wait", "0").data["order"]
        self.stub.lookups[self.stub.orders[0]]["polls"] = 1
        self.assertEqual(self.cli("status", order).code, 0)
        self.stub.forget()
        for args in (("resume",), (*SEARCH, *YES), ("get", self.stub.orders[0])):
            self.check(self.cli(*args), order)
        self.assertEqual((self.cli("cancel", order).code, [r["state"] for r in self.record()]), (0, ["deleted"]))

    def test_a_finished_list_that_nobody_saw_is_not_mistaken_for_a_deleted_one(self):
        self.stub.polls = 2
        listed = self.file("ids.csv", "marketplace,id\njd,100000000001\n")
        order = self.cli("batch", listed, "--action", "product", *YES, "--wait", "0").data["order"]
        while self.cli("status", order).state == "running":
            pass
        done = self.cli("cancel", order)
        self.assertEqual((done.code, [r["state"] for r in self.record()]), (0, ["accepted"]))
        self.assertEqual((self.cli("batch", listed, "--action", "product", *YES).data["order"], len(self.stub.orders)), (order, 1))      # still there to be shown

    def test_reading_what_is_no_longer_there(self):
        """Fonsuma still knows the number, and nothing else. An empty result would say that it cost nothing."""
        listed = self.file("ids.csv", "marketplace,id\njd,100000000001\njd,100000000011\n")
        bought = [self.cli(*SEARCH, *YES).data, self.cli("batch", listed, "--action", "product", *YES).data]
        self.stub.forget()
        for number in (bought[0]["lookup_id"], bought[1]["batch_id"], bought[1]["order"]):
            done = self.cli("get", number)
            self.assertEqual((done.code, done.state, done.data.get("next")), (8, "deleted", None), number)
            self.assertIn("may have been charged", done.data["message"])
        self.assertEqual(done.data["credits"]["used"], 20)      # what a batch cost is still known

    def test_a_deletion_in_the_middle_of_it(self):
        """The reply is lost, and by the time this command asks, the record is gone. Or a copy of the order was faster."""
        plain = self.stub._fault

        def fault(what):
            if what == "GET /v1/requests":
                self.stub.forget()
            return plain(what)
        self.stub.fault("POST /v1/search", "drop_reply")
        self.stub._fault = fault
        done = self.cli(*SEARCH, *YES)
        self.check(done, done.data["order"])
        self.stub._fault = plain
        self.stub.fault("POST /v1/search", "refuse", status=409, code="request_deleted")
        done = self.cli("run", "search", "Tarnfell", "--marketplaces", "jd", *YES)
        self.check(done, done.data["order"])

    def test_an_order_from_another_program_or_key(self):
        order = self.unanswered()
        self.stub.requests[("alpha", "made-elsewhere")] = dict(self.stub.requests[("alpha", order)])
        self.stub.forget()
        for command in ("find", "cancel"):
            done = self.cli(command, "made-elsewhere")
            self.assertEqual((done.code, done.state, done.data.get("next")), (8, "deleted", None))
        self.stub.accounts[BETA] = "alpha"      # the key was replaced, the account is the same
        self.check(self.cli(*SEARCH, *YES, key=BETA), order)

    def test_a_shopping_plan(self):
        """Its record is gone altogether. Then nobody can say whether it ran, and that is what the customer is told."""
        shop = ("shop", "Tarnfell", "--marketplaces", "jd", *YES)
        done = self.cli(*shop)
        self.stub.forget()
        for command in ("resume", "get", "status", "find"):
            self.assertEqual(self.cli(command, done.data["order"]).state, "deleted", command)
        self.assertEqual(self.cli("get", done.data["lookup_id"]).state, "deleted")
        self.stub.polls = 10 ** 6
        open_plan = self.cli("shop", "水壶", "--marketplaces", "jd", *YES, "--wait", "0").data["order"]
        self.stub.lookups[self.stub.orders[1]]["polls"] = 1
        self.assertEqual(self.cli("status", open_plan).code, 0)
        self.stub.forget()
        again = self.cli("shop", "水壶", "--marketplaces", "jd", *YES)
        self.assertEqual((again.code, again.state, again.data["next"], len(self.stub.orders)), (8, "deleted", [f"fonsuma cancel {open_plan}"], 2))
        self.assertEqual((self.cli("cancel", open_plan).code, [r["state"] for r in self.record()]), (0, ["shown", "deleted"]))


class Waiting(Case):
    def test_still_running_then_resume(self):
        self.stub.polls = 10 ** 6
        done = self.cli(*SEARCH, *YES, "--wait", "0.3")
        self.assertEqual((done.code, done.state, done.data["next"]), (7, "running", [f"fonsuma resume {done.data['lookup_id']}"]))
        self.assertEqual(self.cli("status", done.data["lookup_id"]).data["result"]["status"], "running")
        self.assertEqual(self.cli("get", done.data["lookup_id"]).code, 7)
        self.stub.lookups[done.data["lookup_id"]]["polls"] = 2
        again = self.cli(*SEARCH, *YES)      # the same command also continues it
        self.assertEqual((again.code, again.data["order"], len(self.stub.orders)), (0, done.data["order"], 1))

    def test_short_interruptions_while_waiting(self):
        self.stub.polls = 6
        self.stub.fault("GET /v1/lookups/.*", "lose", times=2)
        self.stub.fault("GET /v1/lookups/.*", "refuse", status=429, code="too_many_requests")
        self.stub.fault("GET /v1/lookups/.*", "refuse", status=500, code="internal_error")
        self.assertEqual((self.cli(*SEARCH, *YES).code, len(self.stub.orders)), (0, 1))

    def test_a_result_cut_off_half_way_is_not_shown(self):
        self.stub.polls = 1
        self.stub.fault("GET /v1/lookups/.*", "cut", times=1, claim=10 ** 7)
        self.assertEqual(len(self.cli(*SEARCH, *YES).data["result"]["items"]), 10)

    def test_reading_again_is_free(self):
        bought = self.cli(*SEARCH, *YES)
        for ref in (bought.data["lookup_id"], bought.data["order"], bought.data["order"][:12]):
            again = self.cli("get", ref)
            self.assertEqual((again.code, again.data["result"]["items"]), (0, bought.data["result"]["items"]))
        self.assertEqual((len(self.stub.orders), self.stub.credits["alpha"]), (1, 4980))
        self.assertEqual(self.cli("get", "lk_000000000000").code, 5)
        self.assertEqual(self.cli("get", "nonsense").code, 2)

    def test_find_lists_and_asks(self):
        self.assertEqual(self.cli("find").data["result"], {"orders": []})
        bought = self.cli(*SEARCH, *YES)
        listed, = self.cli("find").data["result"]["orders"]
        self.assertEqual((listed["order"], listed["lookup_id"], listed["credits_used"], listed["lookup"]), (bought.data["order"], bought.data["lookup_id"], 20, "search jd: Tarnfell 保温杯"))
        asked = self.cli("find", bought.data["order"])
        self.assertEqual((asked.code, asked.state, asked.data["lookup_id"], asked.data["credits"]["used"]), (0, "accepted", bought.data["lookup_id"], 20))
        elsewhere = self.cli("find", "a-key-made-by-another-program")      # any Idempotency-Key can be asked about
        self.assertEqual((elsewhere.code, elsewhere.data["messages"][-1]["code"]), (8, "from_elsewhere"))

    def test_a_mistyped_number_is_not_reported_as_closed(self):
        """Closing a number that never existed succeeds at Fonsuma. The customer would believe that the real order is closed."""
        self.stub.fault("POST /v1/search", "lose")
        order = self.cli(*SEARCH, *YES).data["order"]
        self.stub.log.clear()
        for wrong in ("fz-000000", order[:-1] + "x", order + "0", "lk_000000"):
            for command in ("cancel", "find"):
                done = self.cli(command, wrong)
                self.assertNotEqual(done.code, 0, (command, wrong))
        self.assertNotIn("DELETE /v1/requests", self.calls())
        self.assertEqual([r["state"] for r in self.record()], ["sent"])
        self.assertEqual(self.cli("cancel", order[:10]).code, 0)      # the beginning is enough if it is right

    def test_nothing_new_so_far_but_more_behind_it(self):
        """The pages that were read only repeated earlier results. That is free, and not the same as "there is nothing"."""
        real = self.stub.run

        def run(lid):
            real(lid)
            r = self.stub.lookups[lid]
            self.stub.credits["alpha"] += r["credits"]
            part = {"name": "jd", "status": "ok", "count": 0, "next_page": "next:3:0123456789abcdef", "incomplete": {"requested": 10, "delivered": 0, "reason": "repeated_results"}}
            r.update(status="empty", credits=0, count=0, result={"items": [], "marketplaces": [part], "credits_used": 0, "credits_left": 5000})
        self.stub.run = run
        done = self.cli(*SEARCH, *YES)
        self.assertEqual((done.code, done.state, done.data["credits"]["used"], {n["code"] for n in done.data["notes"]}), (6, "incomplete", 0, {"incomplete", "more"}))
        shown = self.text("get", done.data["lookup_id"]).out
        self.assertIn("The pages that were read brought nothing new or fitting, and nothing was charged. There are more pages behind them.", shown)
        self.assertNotIn("Nothing was found", shown)
        self.cli(*SEARCH, *YES, "--after", done.data["lookup_id"])
        self.assertEqual(self.posts("/v1/search")[1][1]["page"], "next:3:0123456789abcdef")

    def test_next_page_without_copying_the_token(self):
        first = self.cli("run", "search", "Tarnfell", "--marketplaces", "jd,douyin", "--yes", "--max-credits", "60")
        second = self.cli("run", "search", "Tarnfell", "--marketplaces", "jd", "--after", first.data["lookup_id"], *YES)
        self.assertEqual(second.code, 0)
        self.assertFalse({x["id"] for x in first.data["result"]["items"]} & {x["id"] for x in second.data["result"]["items"]})
        self.assertEqual(self.posts("/v1/search")[1][1]["page"][:7], "pt1.jdx")
        self.assertNotIn("xxxxxxxx", first.out)      # nor does it bury the results
        self.assertEqual([m.get("more") for m in first.data["result"]["marketplaces"]], [True, True])
        self.assertEqual({n["after"] for n in first.data["notes"] if n["code"] == "more"}, {first.data["lookup_id"]})
        self.assertEqual(self.cli("run", "search", "Tarnfell", "--marketplaces", "jd", "--after", second.data["lookup_id"], *YES).code, 2)
        self.assertEqual(self.cli("run", "search", "Tarnfell", "--marketplaces", "jd,douyin", "--after", first.data["lookup_id"], *YES).code, 2)
        self.assertEqual(len(self.stub.orders), 2)


@unittest.skipIf(os.name == "nt", "needs a terminal")
class Asking(Case):
    def talk(self, answer: str, *args: str):
        """Runs the command in a real terminal and types an answer when it asks."""
        import fcntl
        import pty
        import select
        import termios
        import time

        def own_terminal() -> None:      # so that a typed Ctrl-C reaches the command
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)
            signal.signal(signal.SIGINT, signal.SIG_DFL)
        parent, child = pty.openpty()
        p = subprocess.Popen([*RUN, *args], env=self.env(), stdin=child, stdout=child, stderr=child, close_fds=True, preexec_fn=own_terminal)
        os.close(child)
        seen, end, asked = b"", time.time() + 30, False
        while time.time() < end:
            if select.select([parent], [], [], 0.1)[0]:
                try:
                    more = os.read(parent, 65536)
                except OSError:      # Linux says it this way that the program has ended
                    more = b""
                if not more:
                    break
                seen += more
            elif p.poll() is not None:
                break
            if b"[y/N]" in seen and not asked:
                asked = True
                time.sleep(0.3)      # nobody answers within a millisecond, and Python misses a Ctrl-C that comes just before it starts to read
                os.write(parent, answer.encode())
        p.wait(10)
        os.close(parent)
        self.seen.append(seen.decode("utf-8", "replace"))
        return p.returncode, seen.decode("utf-8", "replace"), asked

    def test_a_person_is_asked_and_can_say_no(self):
        for answer in ("n\n", "\n", "\x04", "sure\n"):
            code, seen, asked = self.talk(answer, *SEARCH)
            self.assertEqual((code, asked, self.stub.orders), (3, True, []), answer)
            self.assertIn("Run this for up to 20 credits? [y/N]", seen)

    def test_yes_runs_it(self):
        code, seen, _ = self.talk("y\n", *SEARCH)
        self.assertEqual((code, len(self.stub.orders)), (0, 1), seen)
        self.assertEqual(self.posts("/v1/search")[0][1]["max_credits"], 20)
        code, seen, _ = self.talk("是\n", *SEARCH, "--lang", "zh")
        self.assertEqual((code, len(self.stub.orders)), (0, 2), seen)
        self.assertIn("是否执行？最多使用 20 积分。", seen)

    def test_the_cost_is_shown_whenever_somebody_is_asked(self):
        code, seen, asked = self.talk("n\n", *SEARCH, "--json")
        self.assertEqual((code, asked), (3, True))
        self.assertLess(seen.index("up to 20 credits ($0.02)"), seen.index("[y/N]"))

    def test_ctrl_c_at_the_question(self):
        code, seen, _ = self.talk("\x03", *SEARCH)
        self.assertEqual((code, self.stub.orders, self.record()), (130, [], []), seen)
        self.assertIn("Nothing was bought", seen)

    def test_a_limit_also_holds_when_asked(self):
        code, _, asked = self.talk("y\n", *SEARCH, "--max-credits", "19")
        self.assertEqual((code, asked, self.stub.orders), (3, False, []))


if __name__ == "__main__":
    unittest.main()
