import os
import unittest
from time import monotonic
from unittest.mock import patch

from patchfinch.checks import Deadline
from patchfinch.client import Client, NoRedirect, TransportError, retry_delay
from patchfinch.workspace import FinchError


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="unit-credential"))
        self.api = Client("https://provider.invalid/v1", "tiny")
        self.deadline = monotonic() + 120

    def test_no_redirect(self):
        self.assertIsNone(NoRedirect().redirect_request(None))

    def test_endpoints(self):
        for url in [
            "http://demo.xyz",
            "https://u:p@test/api",
            "https://provider.invalid?key=a",
            "file:///etc/a",
            "//bad",
            "",
        ]:
            with self.assertRaises(FinchError):
                Client(url, "tiny")

    def test_retry_after(self):
        self.assertEqual(retry_delay({"Retry-After": "7"}, 0), 7)
        self.assertEqual(retry_delay({"Retry-After": "bad"}, 0), 5)

    @patch("patchfinch.client.time.sleep")
    @patch("patchfinch.client.fetch")
    def test_queue(self, fetch, sleep):
        fetch.side_effect = [
            (503, {"Retry-After": "7"}, None),
            (200, None, {"choices": [{"message": {"content": "hello"}}]}),
        ]
        self.assertEqual(self.api("system", "task", self.deadline), "hello")
        self.assertEqual([r["status"] for r in self.api.requests], [503, 200])
        sleep.assert_called_once_with(7)
        self.assertNotIn("unit-credential", str(self.api.requests))

    @patch("patchfinch.client.fetch", return_value=(401, None, None))
    def test_no_retry_auth(self, fetch):
        with self.assertRaises(TransportError):
            self.api("system", "task", self.deadline)
        fetch.assert_called_once()

    @patch("patchfinch.client.fetch", return_value=(200, None, {"choices": []}))
    def test_empty(self, fetch):
        with self.assertRaises(TransportError):
            self.api("s", "t", self.deadline)

    @patch("patchfinch.client.fetch", return_value=(429, {"Retry-After": "300"}, None))
    def test_quota_deadline(self, fetch):
        with self.assertRaises(Deadline):
            self.api("s", "t", self.deadline)

    @patch("patchfinch.client.fetch")
    def test_messages(self, fetch):
        import json

        client = Client("https://provider.invalid/v1", "small", protocol="messages")
        fetch.return_value = (
            200,
            None,
            {
                "content": [{"type": "thinking"}, {"type": "text", "text": "foo"}],
                "stop_reason": "max_tokens",
            },
        )
        self.assertEqual(client("instructions", "ticket", self.deadline), "foo")
        args = fetch.call_args.args
        self.assertTrue(args[0].endswith("/v1/messages"))
        request = json.loads(args[1])
        self.assertEqual(request["system"], "instructions")
        self.assertEqual(request["messages"], [dict(role="user", content="ticket")])
        self.assertTrue(client.requests[0]["truncated"])

    @patch("patchfinch.client.time.sleep")
    @patch("patchfinch.client.fetch")
    def test_fallback_stays_on_endpoint_and_remembers_success(self, fetch, sleep):
        import json

        api = Client("https://provider.invalid/v1", "first", fallbacks=("second",))
        ok = (200, None, {"choices": [{"message": {"content": "response"}}]})
        fetch.side_effect = [(503, {"Retry-After": "2"}, None), ok, ok]
        api("s", "t", self.deadline)
        api("s", "part two", self.deadline)
        self.assertEqual(
            [json.loads(c.args[1])["model"] for c in fetch.call_args_list],
            ["first", "second", "second"],
        )
        self.assertEqual({c.args[0] for c in fetch.call_args_list}, {api.endpoint})
        self.assertEqual([r["model"] for r in api.requests], ["first", "second", "second"])
        sleep.assert_called_once_with(2)

    @patch("patchfinch.client.time.sleep")
    @patch("patchfinch.client.bounded_call")
    def test_timeout_only_switches_if_opted_in(self, call, sleep):
        call.side_effect = [
            Deadline("limit"),
            Deadline("limit"),
            (200, None, {"choices": [{"message": {"content": "ok"}}]}),
        ]
        with self.assertRaises(Deadline):
            self.api("system", "task", self.deadline)
        api = Client("https://provider.invalid/v1", "a", fallbacks=("b",))
        self.assertEqual(api("system", "task", self.deadline), "ok")
        self.assertTrue(api.requests[0]["timed_out"])
        self.assertEqual(api.requests[1]["model"], "b")
        sleep.assert_called_once_with(5)

    @patch("patchfinch.client.time.sleep")
    @patch("patchfinch.client.fetch")
    def test_fallback_bounded_and_no_auth_retry(self, fetch, sleep):
        api = Client("https://provider.invalid/v1", "a", retries=2, fallbacks=("b", "c"))
        fetch.return_value = (503, None, None)
        with self.assertRaises(TransportError):
            api("system", "task", self.deadline)
        self.assertEqual([r["model"] for r in api.requests], ["a", "b", "c"])
        fetch.return_value = (403, None, None)
        with self.assertRaises(TransportError):
            api("system", "task", self.deadline)
        self.assertEqual(len(api.requests), 4)

    def test_invalid_fallbacks(self):
        for values in [("a",), ("b", "c"), ("",), ("unit-credential",)]:
            with self.assertRaises(FinchError):
                Client("https://provider.invalid/v1", "a", retries=1, fallbacks=values)
