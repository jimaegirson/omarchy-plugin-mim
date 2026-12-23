#!/usr/bin/env python3
"""Regression tests for MIM — Make It Mine.

Run from the plugin folder with:  python3 test_mim.py
"""

import base64
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
MIM_PY = HERE / "mim.py"
MIM_INSTALLER = HERE / "mim_installer.py"
STOCK_LOGO = Path("/usr/share/omarchy/logo.txt")

spec = importlib.util.spec_from_file_location("mim_helper", MIM_PY)
mim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mim)

installer_spec = importlib.util.spec_from_file_location("mim_installer", MIM_INSTALLER)
installer = importlib.util.module_from_spec(installer_spec)
installer_spec.loader.exec_module(installer)


def encode_payload(data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def sample_payload(ascii_text: str = " \u2588\u2588\u2588 \n \u2588\u2588\u2588 ", placements=None) -> str:
    return encode_payload({
        "v": 1,
        "ascii": ascii_text,
        "placements": placements or [],
    })


def clean_env(home: Path, runtime: Path) -> dict:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["XDG_RUNTIME_DIR"] = str(runtime)
    env["OMARCHY_PATH"] = "/usr/share/omarchy"
    for key in ("XDG_CONFIG_HOME", "XDG_PICTURES_DIR", "MIM_PNG_DIR"):
        env.pop(key, None)
    return env


class NormalizeTests(unittest.TestCase):
    def test_ae_is_kept_as_its_own_character(self):
        self.assertEqual(mim.normalize_text("Ægirson"), ("ÆGIRSON", []))
        self.assertEqual(mim.normalize_text("ægirson"), ("ÆGIRSON", []))

    def test_ae_uses_custom_glyph_and_keeps_alignment(self):
        tool = mim.find_ascii_tool()
        rows, width = mim.render_raw(tool, "Æ")
        self.assertEqual(rows, mim.AE_GLYPH)
        self.assertEqual(width, mim.AE_WIDTH)
        ae_rows, ae_width = mim.render_raw(tool, "ÆGIRSON")
        plain_rows, plain_width = mim.render_raw(tool, "AEGIRSON")
        self.assertNotEqual(ae_rows, plain_rows)
        self.assertLess(ae_width, plain_width)
        self.assertLessEqual(ae_width, mim.MAX_COLS)
        # Every glyph block is rectangular, so a following letter's columns
        # line up across rows of Æ: the right edge of the G top bar lines up
        # with the right edge of its lower rows as in the plain rendering.
        self.assertTrue(all(len(row) <= ae_width for row in ae_rows))

    def test_accents_fold_and_unsupported_go_to_skipped(self):
        text, skipped = mim.normalize_text("Café 2026!")
        self.assertEqual(text, "CAFE")
        self.assertEqual(skipped, ["2", "0", "6", "!"])

    def test_markup_shaped_name_cannot_survive(self):
        text, skipped = mim.normalize_text('<img src=x onerror="alert(1)">')
        self.assertTrue(text)
        self.assertRegex(text, r"^[A-Z ]+$")
        for bad in "<>=\"()1":
            self.assertNotIn(bad, text)
        self.assertIn("<", skipped)
        self.assertIn(">", skipped)

    def test_markup_in_captions_stays_plain_ascii_and_svg_is_escaped(self):
        skipped = []
        self.assertEqual(mim.normalize_caption("  <Friends> & Co 😀 ", skipped), "<Friends> & Co")
        self.assertEqual(skipped, ["😀"])

        art = " ███ \n ███ "
        composed, _cols, _rows, placements = mim.compose_ascii(
            art, 5, {"topLeft": "<Friends> & Co", "topRight": "", "bottomLeft": "", "bottomRight": ""}
        )
        placements = [p for p in placements if p["text"]]
        width, height, pixels = mim.ascii_to_pixels(composed)
        svg = mim.make_svg(width, height, pixels, "#FFFFFF", placements)
        self.assertIn("&lt;Friends&gt; &amp; Co", svg)
        self.assertNotIn("<Friends>", svg)

    def test_caption_too_long_is_reported(self):
        with self.assertRaises(mim.MimError) as ctx:
            mim.normalize_caption("A" * (mim.MAX_CAPTION + 1), [])
        self.assertEqual(ctx.exception.code, "caption_too_long")
        self.assertEqual(ctx.exception.extra.get("limit"), mim.MAX_CAPTION)

    def test_ae_in_captions_is_preserved(self):
        skipped = []
        self.assertEqual(mim.normalize_caption("Ægirson Æ", skipped), "Ægirson Æ")
        self.assertEqual(mim.normalize_caption("æon", skipped), "æon")
        self.assertEqual(skipped, [])


class ComposeTests(unittest.TestCase):
    def test_captions_overlay_spare_rows(self):
        art = "\n".join(["   ███ ", "  ███  ", "  ███  "])
        composed, cols, rows, placements = mim.compose_ascii(art, 7, {
            "topLeft": "TOP",
            "topRight": "",
            "bottomLeft": "BL",
            "bottomRight": "BR",
        })
        lines = composed.splitlines()
        self.assertEqual((cols, rows), (7, 3))
        self.assertEqual(lines[0], "TOP███")
        self.assertEqual(lines[2], "BL███BR")
        self.assertEqual([(p["name"], p["col"], p["row"]) for p in placements], [
            ("topLeft", 0, 0), ("bottomLeft", 0, 2), ("bottomRight", 5, 2),
        ])

    def test_captions_add_rows_when_art_has_no_room(self):
        art = "████████\n ██████ "
        composed, cols, rows, placements = mim.compose_ascii(art, 8, {
            "topLeft": "TITLE",
            "topRight": "TWO",
            "bottomLeft": "FOOT",
            "bottomRight": "",
        })
        lines = composed.splitlines()
        self.assertEqual((cols, rows), (10, 4))
        self.assertEqual(lines[0], "TITLE  TWO")
        self.assertEqual(lines[3], "FOOT")
        self.assertEqual({p["name"]: p["row"] for p in placements}, {
            "topLeft": 0, "topRight": 0, "bottomLeft": 3,
        })


class QmlSafetyTests(unittest.TestCase):
    def test_every_plain_text_sink_is_explicit(self):
        qml = (HERE / "BarWidget.qml").read_text(encoding="utf-8")
        text_blocks = re.findall(r"\bText \{", qml)
        plain_formats = re.findall(r"textFormat: Text\.PlainText", qml)
        self.assertEqual(len(text_blocks), len(plain_formats))
        self.assertGreater(len(text_blocks), 0)
        # Tooltips are static translated strings, never user-entered text.
        for line in qml.splitlines():
            if "tooltipText:" in line:
                self.assertNotRegex(line, r"inputText|topLeftText|topRightText|bottomLeftText|bottomRightText")


def embedded_installer(qml: str) -> str:
    match = re.search(
        r'readonly property string installerScript: \[\n(.*?)\n  \]\.join\("\\n"\)',
        qml,
        re.S,
    )
    if not match:
        raise AssertionError("installerScript array not found in BarWidget.qml")
    lines = []
    for raw in match.group(1).splitlines():
        item = raw.strip()
        if item.endswith(","):
            item = item[:-1]
        lines.append(json.loads(item))
    return "\n".join(lines)


class InstallerEmbedTests(unittest.TestCase):
    def test_embedded_installer_matches_source_and_compiles(self):
        qml = (HERE / "BarWidget.qml").read_text(encoding="utf-8")
        embedded = embedded_installer(qml)
        self.assertEqual(embedded, MIM_INSTALLER.read_text(encoding="utf-8"))
        self.assertTrue(embedded.isascii())
        compile(embedded, "mim_installer.py", "exec")

    def test_elevated_command_is_fixed_inline_python_not_the_user_writable_helper(self):
        qml = (HERE / "BarWidget.qml").read_text(encoding="utf-8")
        self.assertIn('"sudo /usr/bin/python3 -I -c " + Util.shellQuote(root.installerScript)', qml)
        self.assertNotIn('sudo " + Util.shellQuote(root.helperPath)', qml)
        self.assertNotIn("apply-logo", qml)
        self.assertNotIn("--source", qml)


class PayloadValidationTests(unittest.TestCase):
    def test_valid_payload_round_trips(self):
        payload = sample_payload(
            " \u2588\u2588\u2588 \n \u2588\u2588\u2588 ",
            [{"text": "TOP", "col": 0, "row": 0, "anchor": "start"}],
        )
        ascii_text, placements = installer.decode_payload(payload)
        self.assertEqual(ascii_text, " \u2588\u2588\u2588 \n \u2588\u2588\u2588 ")
        self.assertEqual(placements, [{"text": "TOP", "col": 0, "row": 0, "anchor": "start"}])

    def test_bad_payloads_are_rejected(self):
        bad_payloads = [
            "",
            "not base64!",
            encode_payload({"v": 2, "ascii": "\u2588", "placements": []}),
            encode_payload({"v": 1, "ascii": "", "placements": []}),
            encode_payload({"v": 1, "ascii": "\u2588\x07", "placements": []}),
            encode_payload({"v": 1, "ascii": "\u2588" * 129, "placements": []}),
            encode_payload({"v": 1, "ascii": "\u2588\n" * 49, "placements": []}),
            encode_payload({"v": 1, "ascii": "\u2588", "placements": [{"text": "A\nB", "col": 0, "row": 0, "anchor": "start"}]}),
            encode_payload({"v": 1, "ascii": "\u2588", "placements": [{"text": "A" * 37, "col": 0, "row": 0, "anchor": "start"}]}),
            encode_payload({"v": 1, "ascii": "\u2588", "placements": [{"text": "A", "col": 0, "row": 0, "anchor": "middle"}]}),
            encode_payload({"v": 1, "ascii": "\u2588", "placements": [{"text": "A", "col": -1, "row": 0, "anchor": "start"}]}),
            encode_payload({"v": 1, "ascii": "\u2588", "placements": [{"text": "A", "col": 0, "row": 0, "anchor": "start", "extra": 1}]}),
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload[:40]):
                with self.assertRaises(installer.InstallError):
                    installer.decode_payload(payload)

    def test_root_main_install_boot_and_reset_flow(self):
        with tempfile.TemporaryDirectory(prefix="mim-installer-flow-") as raw:
            root = Path(raw)
            target = root / "ui" / "Logo.qml"
            backup = root / "state" / "Logo.stock.qml"
            target.parent.mkdir(parents=True)
            stock = "import QtQuick\nItem { property color color }\n"
            target.write_text(stock, encoding="utf-8")
            payload = sample_payload(
                " \u2588\u2588\u2588 ",
                [{"text": "TOP", "col": 0, "row": 0, "anchor": "start"}],
            )

            def run(argv, sync_code=0):
                with mock.patch.object(installer.os, "geteuid", return_value=0), \
                     mock.patch.object(installer, "SPLASH_LOGO_PATH", target), \
                     mock.patch.object(installer, "SPLASH_BACKUP_PATH", backup), \
                     mock.patch.object(installer, "run_boot_sync", return_value=sync_code) as sync, \
                     contextlib.redirect_stdout(io.StringIO()) as out, \
                     contextlib.redirect_stderr(io.StringIO()) as err:
                    code = installer.main(argv)
                return code, sync, out.getvalue(), err.getvalue()

            code, sync, _out, _err = run(["--scope", "login", "--payload", payload])
            self.assertEqual(code, 0)
            sync.assert_not_called()
            self.assertTrue(installer.logo_is_mim_managed(target.read_text(encoding="utf-8")))
            self.assertEqual(backup.read_text(encoding="utf-8"), stock)

            code, sync, _out, _err = run(["--scope", "boot", "--payload", payload])
            self.assertEqual(code, 0)
            sync.assert_called_once()

            code, sync, _out, _err = run(["--scope", "reset"])
            self.assertEqual(code, 0)
            sync.assert_called_once()
            self.assertEqual(target.read_text(encoding="utf-8"), stock)

            # A malformed payload or failed boot sync fails closed.
            code, _sync, _out, err = run(["--scope", "login", "--payload", "bad!"])
            self.assertEqual(code, 1)
            self.assertIn("payload", err)
            code, _sync, _out, _err = run(["--scope", "boot", "--payload", payload], sync_code=1)
            self.assertEqual(code, 1)

    def test_caption_quotes_are_json_escaped_not_injected(self):
        payload = sample_payload(
            " \u2588\u2588\u2588 ",
            [{"text": 'A"; Item { injected: true } //', "col": 0, "row": 0, "anchor": "start"}],
        )
        ascii_text, placements = installer.decode_payload(payload)
        qml = installer.build_logo_qml(ascii_text, placements)
        self.assertIn('\\"', qml)
        self.assertNotIn('A"; Item { injected: true }', qml)
        self.assertTrue(qml.startswith(installer.LOGO_MARKER + "\n"))

        # Printable characters in the art grid are ignored by the block parser,
        # so markup-shaped art cannot reach the generated QML either.
        payload = sample_payload('"<script>alert(1)</script>')
        ascii_text, placements = installer.decode_payload(payload)
        qml = installer.build_logo_qml(ascii_text, placements)
        self.assertNotIn("<script>", qml)
        self.assertNotIn("alert", qml)
        self.assertIn('wordmarkPath: ""', qml)


class CliIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="mim-test-")
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.runtime = root / "runtime"
        self.home.mkdir()
        self.runtime.mkdir()
        self.env = clean_env(self.home, self.runtime)

    def tearDown(self):
        self.tmp.cleanup()

    def run_mim(self, *args):
        proc = subprocess.run(
            [sys.executable, str(MIM_PY), *args],
            capture_output=True, text=True, timeout=30, env=self.env,
        )
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            self.fail(f"non-JSON output: {proc.stdout!r} / {proc.stderr!r}")
        return proc, payload

    def test_preview_with_bonus_text(self):
        proc, data = self.run_mim(
            "preview", "--color", "#D7DCCB",
            "--top-left", "Primordial Sage Twins",
            "--bottom-left", "Psychadelic Wizards",
            "--bottom-right", "Trademark",
            "--", "Ægirson",
        )
        self.assertEqual(proc.returncode, 0, data)
        self.assertTrue(data["ok"])
        self.assertEqual(data["text"], "ÆGIRSON")
        self.assertEqual(data["captions"]["bottomRight"], "Trademark")
        self.assertEqual(data["rows"], 10)
        self.assertEqual(data["cols"], 85)
        self.assertLessEqual(data["cols"], mim.MAX_COLS)
        preview = Path(data["preview"])
        self.assertEqual(preview, self.runtime / "mim" / "preview.png")
        self.assertTrue(preview.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        # Preview mode must not touch the screensaver.
        self.assertFalse((self.home / ".config" / "omarchy" / "branding" / "screensaver.txt").exists())

    def test_apply_saves_png_and_ascii_copy_then_reset_restores_stock(self):
        proc, data = self.run_mim("apply", "--", "MIM")
        self.assertEqual(proc.returncode, 0, data)
        self.assertTrue(data["ok"])
        png = Path(data["png"])
        ascii_copy = Path(data["asciiPath"])
        screensaver = Path(data["screensaver"])
        self.assertTrue(png.is_file())
        self.assertTrue(ascii_copy.is_file())
        self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(png.parent, self.home / "Pictures" / "mim")
        self.assertEqual(screensaver.read_text(encoding="utf-8"), ascii_copy.read_text(encoding="utf-8"))
        self.assertEqual(screensaver.read_text(encoding="utf-8"), data["ascii"] + "\n")

        proc, reset = self.run_mim("reset")
        self.assertEqual(proc.returncode, 0, reset)
        self.assertTrue(reset["ok"])
        self.assertEqual(screensaver.read_bytes(), STOCK_LOGO.read_bytes())
        # Reset never deletes the saved PNGs.
        self.assertTrue(png.is_file())
        self.assertTrue(ascii_copy.is_file())

    def test_stage_writes_draft_for_preview_without_applying(self):
        proc, data = self.run_mim(
            "stage", "--top-left", "Primordial Sage Twins",
            "--bottom-right", "Trademark", "--", "Ægirson",
        )
        self.assertEqual(proc.returncode, 0, data)
        self.assertTrue(data["ok"])
        self.assertEqual(data["text"], "ÆGIRSON")
        self.assertEqual(data["captions"]["bottomRight"], "Trademark")
        self.assertEqual(data["rows"], 10)
        draft = Path(data["draft"])
        self.assertEqual(draft, self.runtime / "mim" / "draft.txt")
        self.assertEqual(draft.read_text(encoding="utf-8"), data["ascii"] + "\n")
        # Staging is a draft only: neither the screensaver nor Pictures change.
        self.assertFalse((self.home / ".config" / "omarchy" / "branding" / "screensaver.txt").exists())
        self.assertFalse((self.home / "Pictures").exists())

    def test_caption_variants_do_not_overwrite_each_other(self):
        _, first = self.run_mim("apply", "--top-left", "One", "--", "MIM")
        _, second = self.run_mim("apply", "--top-left", "Two", "--", "MIM")
        _, plain = self.run_mim("apply", "--", "MIM")
        self.assertTrue(first["ok"] and second["ok"] and plain["ok"])
        paths = {first["png"], second["png"], plain["png"]}
        self.assertEqual(len(paths), 3)

    def test_prepare_logo_returns_validated_payload_without_staging_qml(self):
        proc, data = self.run_mim(
            "prepare-logo", "--top-left", "Primordial Sage Twins",
            "--bottom-right", "Trademark", "--", "Ægirson",
        )
        self.assertEqual(proc.returncode, 0, data)
        self.assertTrue(data["ok"])
        self.assertIn("payload", data)
        self.assertNotIn("logo", data)
        self.assertIsInstance(data["payload"], str)
        # No executable or temporary staging file is written anywhere in config.
        self.assertFalse((self.home / ".config" / "omarchy" / "mim").exists())

        ascii_text, placements = installer.decode_payload(data["payload"])
        self.assertEqual(ascii_text, data["ascii"])
        text = installer.build_logo_qml(ascii_text, placements)
        self.assertTrue(text.startswith(installer.LOGO_MARKER + "\n"))
        self.assertIn("import QtQuick.Shapes", text)
        self.assertIn("property color color", text)
        self.assertIn("FontLoader", text)
        self.assertIn(installer.SPLASH_FONT_URL, text)
        self.assertIn("Primordial Sage Twins", text)
        self.assertIn("Trademark", text)
        self.assertIn("path: logo.wordmarkPath", text)
        self.assertIn("ShapePath", text)
        self.assertIn("color: logo.bands[0].color", text)

    def test_install_and_restore_logo_file_round_trip(self):
        with tempfile.TemporaryDirectory(prefix="mim-logo-test-") as raw:
            root = Path(raw)
            target = root / "ui" / "Logo.qml"
            backup = root / "state" / "Logo.stock.qml"
            target.parent.mkdir(parents=True)
            stock = "import QtQuick\nItem { property color color }\n"
            target.write_text(stock, encoding="utf-8")

            def generated(ascii_text: str) -> str:
                payload = sample_payload(ascii_text)
                ascii_data, caption_data = installer.decode_payload(payload)
                return installer.build_logo_qml(ascii_data, caption_data)

            first = generated(" ██ ")
            installer.install_logo_qml(target, backup, first)
            self.assertEqual(backup.read_text(encoding="utf-8"), stock)
            self.assertTrue(target.read_text(encoding="utf-8").startswith(installer.LOGO_MARKER))

            # Replacing a MIM logo again keeps the original stock backup.
            second = generated(" ███ ")
            self.assertNotEqual(first, second)
            installer.install_logo_qml(target, backup, second)
            self.assertEqual(backup.read_text(encoding="utf-8"), stock)
            self.assertEqual(target.read_text(encoding="utf-8"), second)

            self.assertTrue(installer.restore_logo_file(target, backup))
            self.assertEqual(target.read_text(encoding="utf-8"), stock)
            self.assertFalse(installer.restore_logo_file(target, backup))

            # A newer stock Logo.qml is never overwritten by Reset.
            newer_stock = "import QtQuick\n// newer stock\nItem { }\n"
            target.write_text(newer_stock, encoding="utf-8")
            self.assertFalse(installer.restore_logo_file(target, backup))
            self.assertEqual(target.read_text(encoding="utf-8"), newer_stock)

            # A file that is not MIM-managed is refused untouched.
            with self.assertRaises(installer.InstallError):
                installer.install_logo_qml(target, backup, "import QtQuick\nItem {}\n")
            self.assertEqual(target.read_text(encoding="utf-8"), newer_stock)

    def test_inline_installer_refuses_to_run_without_root(self):
        if os.geteuid() == 0:
            self.skipTest("running as root")
        script = embedded_installer((HERE / "BarWidget.qml").read_text(encoding="utf-8"))
        proc = subprocess.run(
            [sys.executable, "-I", "-c", script, "--scope", "login", "--payload", sample_payload()],
            capture_output=True, text=True, timeout=30, env=self.env,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("needs root", proc.stderr)

    def test_errors_are_codes_not_markup(self):
        proc, data = self.run_mim("preview", "--", "123 !!!")
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"], "no_letters")

        proc, data = self.run_mim("apply", "--top-left", "A" * (mim.MAX_CAPTION + 1), "--", "MIM")
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(data["error"], "caption_too_long")
        self.assertFalse((self.home / ".config" / "omarchy" / "branding" / "screensaver.txt").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
