import csv
import importlib.machinery
import importlib.util
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LOADER = importlib.machinery.SourceFileLoader("toolbox", str(ROOT / "scripts/prepper-download-toolbox"))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
TOOLBOX = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(TOOLBOX)


def asset(name, size=1000, digest=""):
    return {"name": name, "size": size, "digest": digest,
            "browser_download_url": f"https://github.com/example/{name}"}


class SelectAssetsTests(unittest.TestCase):
    def test_include_exclude_and_size_cap(self):
        assets = [
            asset("App-2.0-win64.zip"), asset("App-2.0-linux-x64.AppImage"),
            asset("App-2.0-linux-arm64.AppImage"), asset("App-2.0-macos.dmg"),
            asset("App-2.0-win64-huge.zip", size=900 * 1024**2),
        ]
        chosen = TOOLBOX.select_assets(
            assets, r"(?i)(win64|windows).*\.zip$|linux.*\.AppImage$", r"(?i)(arm|macos)", 500 * 1024**2
        )
        self.assertEqual([item["name"] for item in chosen],
                         ["App-2.0-win64.zip", "App-2.0-linux-x64.AppImage"])

    def test_digest_is_used_when_present(self):
        chosen = TOOLBOX.select_assets([asset("a.exe", digest="sha256:" + "ab" * 32)], r"\.exe$", "", 10**6)
        self.assertEqual(chosen[0]["sha256"], "ab" * 32)

    def test_missing_digest_and_zero_size(self):
        chosen = TOOLBOX.select_assets([asset("a.exe"), asset("b.exe", size=0)], r"\.exe$", "", 10**6)
        self.assertEqual([item["name"] for item in chosen], ["a.exe"])
        self.assertEqual(chosen[0]["sha256"], "")


class SafeNameTests(unittest.TestCase):
    def test_paths_and_odd_characters_are_neutralised(self):
        self.assertEqual(TOOLBOX.safe_name("../../etc/passwd"), "passwd")
        self.assertEqual(TOOLBOX.safe_name("a b&c.zip"), "a_b_c.zip")
        self.assertEqual(TOOLBOX.safe_name(".hidden"), "hidden")
        with self.assertRaises(ValueError):
            TOOLBOX.safe_name("/")


class ManifestTests(unittest.TestCase):
    def test_every_row_is_well_formed(self):
        with (ROOT / "content/toolbox-manifest.csv").open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream, restkey="extra"))
        self.assertGreater(len(rows), 3)
        for row in rows:
            self.assertNotIn("extra", row, row)
            self.assertIn(row["kind"], {"github", "url"})
            self.assertRegex(row["category"], r"^[a-z0-9-]+$")
            self.assertGreater(int(row["max_mib"]), 0)
            if row["kind"] == "github":
                self.assertRegex(row["source"], TOOLBOX.REPO_PATTERN)
                re.compile(row["include"])
                if row["exclude"]:
                    re.compile(row["exclude"])
            else:
                self.assertTrue(row["source"].startswith("https://"))


class RunTests(unittest.TestCase):
    def test_failed_rows_are_skipped_and_exit_code_is_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            manifest = tmp / "m.csv"
            manifest.write_text(
                "kind,category,source,include,exclude,max_mib,description\n"
                "github,tools,example/missing,\\.exe$,,10,test\n", encoding="utf-8")
            with patch.object(TOOLBOX, "MANIFEST", manifest), patch.object(TOOLBOX, "DEST", tmp / "out"), \
                    patch.object(TOOLBOX, "github_items", side_effect=LookupError("no match")):
                self.assertEqual(TOOLBOX.main(), 0)
            self.assertTrue((tmp / "out/SOURCES.txt").is_file())

    def test_failures_are_written_to_the_result_file(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            manifest = tmp / "m.csv"
            manifest.write_text(
                "kind,category,source,include,exclude,max_mib,description\n"
                "github,tools,example/missing,\\.exe$,,10,test\n", encoding="utf-8")
            with patch.object(TOOLBOX, "MANIFEST", manifest), patch.object(TOOLBOX, "DEST", tmp / "out"), \
                    patch.object(TOOLBOX, "STATE_DIR", tmp / "state"), \
                    patch.object(TOOLBOX, "github_items", side_effect=LookupError("no match")):
                TOOLBOX.main()
            result = json.loads((tmp / "state/toolbox-result.json").read_text())
            self.assertEqual(result["failed"], 1)
            self.assertEqual(result["failures"][0]["collection"], "github:example/missing")
            self.assertEqual(result["failures"][0]["message"], "no match")
            self.assertFalse(result["failures"][0]["required"])

    def test_missing_manifest_is_not_an_error(self):
        with patch.object(TOOLBOX, "MANIFEST", Path("/nonexistent/manifest.csv")):
            self.assertEqual(TOOLBOX.main(), 0)


class FetchAndProbeTests(unittest.TestCase):
    def fake_aria(self, content):
        def run(command, check=True):
            folder = Path(command[command.index("--dir") + 1])
            (folder / command[command.index("--out") + 1]).write_bytes(content)
        return run

    def test_html_error_page_saved_as_pdf_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            item = {"name": "a.pdf", "size": 0, "url": "https://example.test/a.pdf", "sha256": ""}
            with patch.object(TOOLBOX, "RESERVE_GIB", 0), \
                    patch.object(TOOLBOX.subprocess, "run", self.fake_aria(b"<html>Access Denied</html>")):
                with self.assertRaisesRegex(ValueError, "not a PDF"):
                    TOOLBOX.fetch(item, Path(tmp), 60 * 1024**2)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_real_pdf_with_unknown_size_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            item = {"name": "a.pdf", "size": 0, "url": "https://example.test/a.pdf", "sha256": ""}
            with patch.object(TOOLBOX, "RESERVE_GIB", 0), \
                    patch.object(TOOLBOX.subprocess, "run", self.fake_aria(b"%PDF-1.7 body")):
                self.assertTrue(TOOLBOX.fetch(item, Path(tmp), 60 * 1024**2))
            self.assertEqual((Path(tmp) / "a.pdf").read_bytes(), b"%PDF-1.7 body")
            self.assertFalse((Path(tmp) / "a.pdf.part").exists())

    def test_oversized_download_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            item = {"name": "a.pdf", "size": 0, "url": "https://example.test/a.pdf", "sha256": ""}
            with patch.object(TOOLBOX, "RESERVE_GIB", 0), \
                    patch.object(TOOLBOX.subprocess, "run", self.fake_aria(b"%PDF-" + b"x" * 2000)):
                with self.assertRaisesRegex(ValueError, "larger than"):
                    TOOLBOX.fetch(item, Path(tmp), 1024)

    def test_probe_falls_back_to_get_when_head_is_refused(self):
        import http.server
        import threading

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send_response(405)
                self.end_headers()

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "1234")
                self.end_headers()
                self.wfile.write(b"x" * 1234)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/part.pdf"
        self.assertEqual(TOOLBOX.probe(url), (url, 1234))


if __name__ == "__main__":
    unittest.main()
