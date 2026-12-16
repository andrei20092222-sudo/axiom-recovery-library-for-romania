import importlib.machinery
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/prepper-power-serve"
LOADER = importlib.machinery.SourceFileLoader("power_serve", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
POWER = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(POWER)

JSON_HEADERS = {"Content-Type": "application/json", "Host": "10.10.10.1"}


def body(**fields):
    return json.dumps(fields).encode("utf-8")


class CheckRequestTests(unittest.TestCase):
    def setUp(self):
        POWER.LIMITER.failures.clear()

    def test_valid_actions_are_accepted(self):
        self.assertEqual(POWER.check_request(JSON_HEADERS, body(action="poweroff"), "")[::2], (200, "poweroff"))
        self.assertEqual(POWER.check_request(JSON_HEADERS, body(action="reboot"), "")[::2], (200, "reboot"))

    def test_rejects_non_json_content_type(self):
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Host": "10.10.10.1"}
        self.assertEqual(POWER.check_request(headers, body(action="poweroff"), "")[0], 415)

    def test_rejects_cross_site_origin(self):
        headers = dict(JSON_HEADERS, Origin="http://evil.example")
        self.assertEqual(POWER.check_request(headers, body(action="poweroff"), "")[0], 403)

    def test_accepts_same_origin(self):
        headers = dict(JSON_HEADERS, Origin="http://10.10.10.1")
        self.assertEqual(POWER.check_request(headers, body(action="poweroff"), "")[0], 200)

    def test_rejects_unknown_action_and_bad_json(self):
        self.assertEqual(POWER.check_request(JSON_HEADERS, body(action="rm -rf /"), "")[0], 400)
        self.assertEqual(POWER.check_request(JSON_HEADERS, b"not json", "")[0], 400)
        self.assertEqual(POWER.check_request(JSON_HEADERS, b"[1]", "")[0], 400)

    def test_pin_is_enforced(self):
        self.assertEqual(POWER.check_request(JSON_HEADERS, body(action="poweroff"), "4821")[0], 403)
        self.assertEqual(POWER.check_request(JSON_HEADERS, body(action="poweroff", pin="0000"), "4821")[0], 403)
        self.assertEqual(POWER.check_request(JSON_HEADERS, body(action="poweroff", pin="4821"), "4821")[0], 200)

    def test_wrong_pins_lock_out_even_the_right_pin(self):
        for attempt in range(POWER.MAX_FAILURES):
            status = POWER.check_request(JSON_HEADERS, body(action="poweroff", pin="bad"), "4821", now=100.0 + attempt)[0]
            self.assertEqual(status, 403)
        locked = POWER.check_request(JSON_HEADERS, body(action="poweroff", pin="4821"), "4821", now=110.0)
        self.assertEqual(locked[0], 429)
        later = POWER.check_request(JSON_HEADERS, body(action="poweroff", pin="4821"), "4821", now=100.0 + POWER.LOCKOUT_SECONDS + 10)
        self.assertEqual(later[0], 200)


class ReadPinTests(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.env"
            path.write_text(text, encoding="utf-8")
            return POWER.read_pin(path)

    def test_missing_empty_and_quoted_values(self):
        self.assertEqual(POWER.read_pin(Path("/nonexistent/config.env")), "")
        self.assertEqual(self.read("HOTSPOT_SSID=x\nPOWER_PIN=\n"), "")
        self.assertEqual(self.read("HOTSPOT_SSID=x\n"), "")
        self.assertEqual(self.read("POWER_PIN=4821\n"), "4821")
        self.assertEqual(self.read("POWER_PIN='ab12cd'\n"), "ab12cd")
        self.assertEqual(self.read("POWER_PIN='unterminated\n"), "")


class ServerTests(unittest.TestCase):
    def setUp(self):
        POWER.LIMITER.failures.clear()
        self.scheduled = []
        self.enterContext(patch.object(POWER, "schedule", self.scheduled.append))
        self.pin = ""
        self.enterContext(patch.object(POWER, "read_pin", lambda: self.pin))
        self.server = POWER.ThreadingHTTPServer(("127.0.0.1", 0), POWER.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def request(self, path, data=None, content_type="application/json"):
        request = urllib.request.Request(self.base + path, data=data)
        if data is not None:
            request.add_header("Content-Type", content_type)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_get_reports_pin_requirement(self):
        self.assertEqual(self.request("/api/power"), (200, {"enabled": True, "pin_required": False}))
        self.pin = "4821"
        self.assertEqual(self.request("/api/power")[1]["pin_required"], True)

    def test_post_schedules_the_action(self):
        status, payload = self.request("/api/power", body(action="poweroff"))
        self.assertEqual(status, 200)
        self.assertEqual(payload["action"], "poweroff")
        self.assertEqual(self.scheduled, ["poweroff"])

    def test_refused_post_schedules_nothing(self):
        self.pin = "4821"
        self.assertEqual(self.request("/api/power", body(action="reboot", pin="x"))[0], 403)
        self.assertEqual(self.request("/api/power", body(action="reboot"), "text/plain")[0], 415)
        self.assertEqual(self.request("/other", body(action="reboot"))[0], 404)
        self.assertEqual(self.scheduled, [])

    def test_oversized_body_is_rejected(self):
        status, _ = self.request("/api/power", b"x" * (POWER.MAX_BODY + 1))
        self.assertEqual(status, 400)
        self.assertEqual(self.scheduled, [])

    def test_run_action_uses_fixed_systemctl_command(self):
        with patch.object(POWER.subprocess, "run") as run:
            POWER.run_action("poweroff")
        run.assert_called_once_with([POWER.SYSTEMCTL, "--no-block", "poweroff"], check=False)


if __name__ == "__main__":
    unittest.main()
