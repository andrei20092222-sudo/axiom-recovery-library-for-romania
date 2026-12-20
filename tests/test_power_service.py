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


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        POWER.LIMITER.failures.clear()
        self.started = []
        self.enterContext(patch.object(POWER, "start_maintenance", self.started.append))
        self.enterContext(patch.object(POWER, "log_text", lambda: "line one\nline two"))
        self.pin = ""
        self.enterContext(patch.object(POWER, "read_pin", lambda: self.pin))
        self.server = POWER.ThreadingHTTPServer(("127.0.0.1", 0), POWER.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def post(self, path, **fields):
        request = urllib.request.Request(self.base + path, data=body(**fields))
        request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_actions_are_kept_apart(self):
        self.assertEqual(self.post("/api/maint", action="poweroff")[0], 400)
        self.assertEqual(self.post("/api/power", action="retry-downloads")[0], 400)
        self.assertEqual(self.started, [])

    def test_retry_and_restart_start_the_background_job(self):
        self.assertEqual(self.post("/api/maint", action="retry-downloads")[1]["action"], "retry-downloads")
        self.assertEqual(self.post("/api/maint", action="restart-kiwix")[0], 200)
        self.assertEqual(self.started, ["retry-downloads", "restart-kiwix"])

    def test_show_log_returns_text_and_starts_nothing(self):
        status, payload = self.post("/api/maint", action="show-log")
        self.assertEqual((status, payload["text"]), (200, "line one\nline two"))
        self.assertEqual(self.started, [])

    def test_pin_protects_maintenance_too(self):
        self.pin = "4821"
        self.assertEqual(self.post("/api/maint", action="show-log")[0], 403)
        self.assertEqual(self.post("/api/maint", action="retry-downloads", pin="4821")[0], 200)
        self.assertEqual(self.started, ["retry-downloads"])

    def test_commands_are_fixed_lists(self):
        with patch.object(POWER.subprocess, "run") as run:
            POWER.run_maintenance("retry-downloads")
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            [POWER.SYSTEMCTL, "reset-failed", "prepper-content-download.service"],
            [POWER.SYSTEMCTL, "--no-block", "start", "prepper-retry.service"],
        ])
        with patch.object(POWER.subprocess, "run") as run:
            POWER.run_maintenance("restart-kiwix")
        run.assert_called_once_with([POWER.SYSTEMCTL, "--no-block", "restart", "prepper-kiwix.service"], check=False)

    def test_log_text_limits_and_handles_errors(self):
        class Done:
            stdout = ("x" * (POWER.LOG_MAX_CHARS + 500)).encode()
        # log_text is patched in setUp, so load a fresh copy of the script to test the real one
        loader = importlib.machinery.SourceFileLoader("power_real", str(SCRIPT))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        real = importlib.util.module_from_spec(spec)
        loader.exec_module(real)
        with patch.object(real.subprocess, "run", return_value=Done()):
            self.assertEqual(len(real.log_text()), real.LOG_MAX_CHARS)
        with patch.object(real.subprocess, "run", side_effect=OSError):
            self.assertEqual(real.log_text(), "The log could not be read.")


if __name__ == "__main__":
    unittest.main()


class NginxProxyTests(unittest.TestCase):
    def test_helper_locations_forward_the_browser_host(self):
        # Without this, nginx sends Host 127.0.0.1:8092 and the helper's Origin check
        # answers "Cross-site requests are not allowed." to every button.
        conf = (Path(__file__).resolve().parents[1] / "nginx" / "prepper-library.conf").read_text()
        for location in ("= /api/power", "= /api/maint"):
            start = conf.index(f"location {location}")
            block = conf[start:conf.index("\n    }", start)]
            self.assertIn("proxy_set_header Host $http_host;", block, location)


class MyFilesProbeTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1]

    def test_portal_never_probes_the_password_protected_page(self):
        script = (self.ROOT / "assets" / "portal" / "app.js").read_text()
        self.assertIn("fetch('/my-files-status'", script)
        self.assertNotIn("fetch('/my-files/'", script)

    def test_status_location_exists_and_tolerates_a_missing_flag_file(self):
        conf = (self.ROOT / "nginx" / "prepper-library.conf").read_text()
        start = conf.index("location = /my-files-status")
        block = conf[start:conf.index("\n    }", start)]
        self.assertIn("prepper-my-files-flag*.conf", block)

    def test_installer_writes_a_flag_for_both_cases(self):
        script = (self.ROOT / "install.sh").read_text()
        self.assertIn("return 204;", script)
        self.assertIn("return 404;", script)
