"""Offline tests: no desktop actions or real Bedrock requests."""

import base64
from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bedrock_client
import main
import showing_total


def response(status, body):
    return Mock(status_code=status, json=Mock(return_value=body))


class ShowingFlowTests(unittest.TestCase):
    def test_total_parser_accepts_zero_and_thousands_but_rejects_guesses(self):
        for text, expected in [("2987", 2987), ("2,987", 2987), ("0", 0), (" 42\n", 42)]:
            self.assertEqual(showing_total.parse_total(text), expected)
        for text in ["UNKNOWN", "", "Showing: 1-20 of 2,987", "2,98", "-1", "2.5", "20 or 2987"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                showing_total.parse_total(text)

    def test_crop_uses_label_top_left_and_exact_size_without_resizing(self):
        gui = Mock()
        gui.size.return_value = (1280, 720)
        desktop = gui.screenshot.return_value
        desktop.size = (1920, 1080)
        shot = desktop.crop.return_value
        shot.size = (200, 25)
        shot.save.side_effect = lambda buffer, format: buffer.write(b"captured-png")
        image_module = MagicMock()
        image_module.open.return_value.__enter__.return_value.size = (47, 19)
        with tempfile.TemporaryDirectory() as folder, \
             patch.dict(sys.modules, {"PIL": types.SimpleNamespace(Image=image_module)}), \
             patch.object(showing_total, "SCREENSHOTS_DIR", Path(folder)), \
             patch.object(showing_total, "find_button_by_template", return_value=(233, 970)), \
             patch.object(showing_total, "resolve_reference_path", return_value=Path("showing.png")):
            data, path = showing_total.capture_showing(gui, "2026-12-21")
            gui.screenshot.assert_called_once_with()
            gui.size.assert_not_called()
            desktop.crop.assert_called_once_with((210, 961, 410, 986))
            shot.resize.assert_not_called()
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(data, b"captured-png")

    def test_crop_shifts_inward_at_bottom_and_right_edges(self):
        for position, expected in [
            ((233, 1070), (210, 1055, 410, 1080)),
            ((1893, 970), (1720, 961, 1920, 986)),
            ((1893, 1070), (1720, 1055, 1920, 1080)),
        ]:
            with self.subTest(position=position):
                box = showing_total.showing_crop_box(position, (47, 19), (1920, 1080))
                self.assertEqual(box, expected)
                self.assertEqual((box[2] - box[0], box[3] - box[1]), (200, 25))

    def test_crop_rejects_invalid_matches_and_small_screens(self):
        for position, dimensions in [
            ((0, 0), (1920, 1080)),
            ((1930, 970), (1920, 1080)),
            ((233, 1090), (1920, 1080)),
            ((50, 10), (150, 25)),
        ]:
            with self.subTest(position=position, dimensions=dimensions), self.assertRaises(RuntimeError):
                showing_total.showing_crop_box(position, (47, 19), dimensions)

    def test_missing_label_does_not_capture(self):
        gui, client = Mock(), Mock()
        with patch.dict(sys.modules, {"PIL": types.SimpleNamespace(Image=Mock())}), \
             patch.object(showing_total, "find_button_by_template", return_value=None):
            with self.assertRaisesRegex(showing_total.ShowingNotFoundError, "not found"):
                showing_total.read_showing_total(gui, client, "2026-12-21")
        gui.screenshot.assert_not_called()
        client.converse.assert_not_called()

    def test_missing_showing_skips_date_and_finishes_on_missing_final_date(self):
        gui, client = Mock(), Mock()
        outcomes = [
            showing_total.ShowingNotFoundError("not found"),
            {"total": 5, "screenshot": "crop.png"},
            showing_total.ShowingNotFoundError("not found"),
        ]
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(main, "RESULTS_PATH", Path(folder) / "results.json"), \
             patch.object(main, "wait_for_practice_home"), \
             patch.object(main, "find_button_by_template", return_value=(100, 100)), \
             patch.object(main, "read_showing_total", side_effect=outcomes) as reader, \
             patch.object(main, "download_eras", return_value=5) as downloader:
            results = main.run_date_flow(gui, date(2026, 12, 21), date(2026, 12, 23), client)
            self.assertEqual([c.args[2] for c in reader.call_args_list],
                             ["2026-12-21", "2026-12-22", "2026-12-23"])
            downloader.assert_called_once_with(gui, 5)
            self.assertEqual([r["date"] for r in results], ["12/21/2026", "12/22/2026", "12/23/2026"])
            for result in (results[0], results[2]):
                self.assertEqual(result["status"], "skipped")
                self.assertEqual(result["reason"], "showing.png not found")
                self.assertNotIn("total", result)
            self.assertEqual(results[1]["save_sequences_completed"], 5)
            self.assertEqual(json.loads(main.RESULTS_PATH.read_text()), results)

    def test_sends_original_png_and_rejects_truncated_reply(self):
        client = Mock()
        reply = {"output": {"message": {"content": [{"text": "2987"}]}}}
        client.converse.return_value = reply
        with patch.object(showing_total, "capture_showing", return_value=(b"png", Path("crop.png"))):
            result = showing_total.read_showing_total(Mock(), client, "2026-12-21")
            self.assertEqual(result["total"], 2987)
            request = client.converse.call_args.kwargs
            self.assertEqual(request["model_id"], "amazon.nova-pro-v1:0")
            self.assertEqual(request["messages"][0]["content"][0]["image"]["source"]["bytes"], b"png")
            reply["stopReason"] = "max_tokens"
            with self.assertRaisesRegex(RuntimeError, "truncated"):
                showing_total.read_showing_total(Mock(), client, "2026-12-21")

    def test_each_inclusive_date_reads_total_after_final_enter(self):
        gui, client = Mock(), Mock()

        def read_total(actual_gui, actual_client, day):
            self.assertIs(actual_gui, gui)
            self.assertIs(actual_client, client)
            self.assertEqual(gui.mock_calls[-5:], [
                call.press("tab"), call.write("rec", interval=0.02),
                call.press("enter"), call.press("tab"), call.press("enter"),
            ])
            return {"total": 2987, "screenshot": f"{day}.png"}

        with tempfile.TemporaryDirectory() as folder, \
             patch.object(main, "RESULTS_PATH", Path(folder) / "results.json"), \
             patch.object(main, "wait_for_practice_home"), \
             patch.object(main, "find_button_by_template", return_value=(100, 100)) as finder, \
             patch.object(main, "download_eras", return_value=2987) as downloader, \
             patch.object(main, "read_showing_total", side_effect=read_total) as reader:
            results = main.run_date_flow(gui, date(2028, 2, 28), date(2028, 3, 1), client)
            self.assertEqual([r["date"] for r in results], ["02/28/2028", "02/29/2028", "03/01/2028"])
            self.assertEqual(reader.call_count, 3)
            self.assertEqual(downloader.call_args_list, [call(gui, 2987)] * 3)
            self.assertEqual([c.args[0] for c in finder.call_args_list],
                             ["era.png", "look-for.png", "look-for.png", "look-for.png"])
            for day in ["02/28/2028", "02/29/2028", "03/01/2028"]:
                gui.assert_has_calls([
                    call.click(150, 100), call.hotkey("ctrl", "a"), call.write(day, interval=0.02),
                ])
            self.assertEqual(json.loads(main.RESULTS_PATH.read_text()), results)
            self.assertEqual(gui.PAUSE, 0.5)

    def test_missing_look_for_stops_before_date_entry(self):
        gui = Mock()
        with patch.object(main, "wait_for_practice_home"), \
             patch.object(main, "find_button_by_template", side_effect=[(100, 100), None]):
            with self.assertRaisesRegex(RuntimeError, "look-for.png"):
                main.run_date_flow(gui, date(2026, 12, 21), date(2026, 12, 21), Mock())
        gui.write.assert_not_called()
        gui.hotkey.assert_not_called()

    def test_unreadable_total_stops_before_next_date(self):
        gui = Mock()
        with patch.object(main, "wait_for_practice_home"), \
             patch.object(main, "find_button_by_template", return_value=(1, 1)), \
             patch.object(main, "read_showing_total", side_effect=ValueError("unreadable")):
            with self.assertRaises(ValueError):
                main.run_date_flow(gui, date(2026, 12, 21), date(2026, 12, 22), Mock())
        self.assertEqual(gui.write.call_args_list, [call("12/21/2026", interval=0.02), call("rec", interval=0.02)])

    def test_proxy_uses_tebra_license_headers_and_medicares_base64_contract(self):
        client = bedrock_client.BedrockClient("test@example.invalid", "test-only")
        valid = {"allowed": True, "active": True, "blacklisted": False}
        with patch("requests.post", side_effect=[response(200, valid), response(200, {"output": {}})]) as post:
            client.activate()
            client.converse("amazon.nova-pro-v1:0", [], [{"image": {"source": {"bytes": b"png"}}}])
        activation = post.call_args_list[0].kwargs["json"]
        self.assertEqual(activation["bot_name"], "tebra-era-download")
        self.assertNotIn("action", activation)
        request = post.call_args.kwargs
        self.assertEqual(request["headers"]["X-Bot-Name"], "tebra-era-download")
        self.assertEqual(request["headers"]["X-License-Key"], "test-only")
        self.assertEqual(request["headers"]["X-License-Email"], "test@example.invalid")
        self.assertEqual(request["json"]["messages"][0]["image"]["source"]["bytes"], {"__b64__": base64.b64encode(b"png").decode()})

    def test_proxy_refreshes_once_and_preserves_denial(self):
        client = bedrock_client.BedrockClient("test@example.invalid", "test-only")
        client.activated = True
        valid = {"allowed": True, "active": True, "blacklisted": False}
        with patch("requests.post", side_effect=[response(401, {}), response(200, valid), response(401, {"reason": "revoked"})]) as post:
            with self.assertRaisesRegex(RuntimeError, "revoked"):
                client.converse("amazon.nova-pro-v1:0", [], [])
        self.assertEqual(post.call_count, 3)
        with patch("requests.post", return_value=response(403, {"reason": "bot_not_allowed"})):
            with self.assertRaisesRegex(RuntimeError, "bot_not_allowed"):
                client.activate()
        self.assertFalse(client.activated)


if __name__ == "__main__":
    unittest.main()
