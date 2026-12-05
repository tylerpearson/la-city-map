"""net.get: one GET with retry, then SystemExit naming the URL."""
import unittest
from unittest.mock import patch

from tests import _path  # noqa: F401
import net


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


@patch("sys.stderr")
@patch("net.time.sleep")
@patch("urllib.request.urlopen")
class Get(unittest.TestCase):
    def test_returns_the_body_with_params_and_agent(self, urlopen, sleep, _):
        urlopen.return_value = FakeResponse(b"ok")
        self.assertEqual(net.get("https://example.test/q", {"a": "b c", "n": 1}), b"ok")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.full_url, "https://example.test/q?a=b+c&n=1")
        self.assertEqual(req.get_header("User-agent"), net.UA["User-Agent"])
        sleep.assert_not_called()

    def test_retries_then_succeeds(self, urlopen, sleep, _):
        urlopen.side_effect = [OSError("down"), OSError("down"), FakeResponse(b"ok")]
        self.assertEqual(net.get("https://example.test/q"), b"ok")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])

    def test_gives_up_naming_the_url(self, urlopen, sleep, _):
        urlopen.side_effect = OSError("down")
        with self.assertRaises(SystemExit) as err:
            net.get("https://example.test/q", {"x": 1})
        self.assertIn("https://example.test/q?x=1", str(err.exception))
        self.assertEqual(urlopen.call_count, net.TRIES)

    def test_a_parse_failure_is_retried(self, urlopen, sleep, _):
        urlopen.side_effect = [FakeResponse(b"<html>"), FakeResponse(b'{"a": 1}')]
        self.assertEqual(net.get_json("https://example.test/q"), {"a": 1})
        self.assertEqual(urlopen.call_count, 2)

    def test_tries_and_wait_can_be_set(self, urlopen, sleep, _):
        urlopen.side_effect = OSError("down")
        with self.assertRaises(SystemExit):
            net.get("https://example.test/q", tries=3, wait=2)
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2, 4])

    def test_post_sends_a_form_body(self, urlopen, sleep, _):
        urlopen.return_value = FakeResponse(b"ok")
        self.assertEqual(net.post("https://example.test/q", {"where": "a = 1"}), b"ok")
        req = urlopen.call_args.args[0]
        self.assertEqual((req.full_url, req.data, req.get_method()), ("https://example.test/q", b"where=a+%3D+1", "POST"))

    def test_get_json_parses(self, urlopen, sleep, _):
        urlopen.return_value = FakeResponse(b'{"count": 3}')
        self.assertEqual(net.get_json("https://example.test/q", {"f": "json"}), {"count": 3})


if __name__ == "__main__":
    unittest.main()
