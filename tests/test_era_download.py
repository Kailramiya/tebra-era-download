import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import era_download


class DownloadTests(unittest.TestCase):
    def setUp(self):
        sleep_patch = patch.object(era_download.time, "sleep")
        self.sleep = sleep_patch.start()
        self.addCleanup(sleep_patch.stop)
        self.gui = Mock()
        self.gui.size.return_value = (1920, 1080)
        self.coords = {
            "received.png": (100, 200),
            "view.png": (300, 300),
            "save-as.png": (400, 400),
            "cancel.png": (450, 450),
            "next-page.png": (500, 500),
        }

    def test_exact_sequence_and_row_offsets(self):
        self.gui.attach_mock(self.sleep, "wait")
        with patch.object(era_download, "find_button_by_template", side_effect=lambda name, **kw: self.coords[name]) as finder, \
             patch.object(era_download, "datetime") as clock:
            clock.now.return_value.strftime.side_effect = ["20261221_123456_123456", "20261221_123501_123456"]
            count = era_download.download_eras(self.gui, 2)
        self.assertEqual(count, 2)
        expected = []
        for i, filename in enumerate(["20261221_123456_123456", "20261221_123501_123456"], 1):
            expected += [call.size(), call.click(100, 220 + (i - 1) * 16), call.press("enter"),
                         call.wait(1.0), call.click(400, 400), call.wait(1.0),
                         call.hotkey("ctrl", "a"), call.write(filename, interval=0.02),
                         call.wait(1.0), call.press("enter"), call.press("esc")]
        self.assertEqual(self.gui.mock_calls, expected)
        self.assertEqual([c.args[0] for c in finder.call_args_list],
                         ["received.png", "view.png", "save-as.png", "cancel.png", "received.png",
                          "view.png", "save-as.png", "cancel.png", "received.png"])
        self.assertEqual(self.gui.PAUSE, 0.5)

    def test_reported_received_coordinates_click_each_row_once(self):
        self.coords["received.png"] = (728, 270)
        with patch.object(era_download, "find_button_by_template", side_effect=lambda name, **kw: self.coords[name]):
            self.assertEqual(era_download.download_eras(self.gui, 5), 5)
        row_clicks = [c for c in self.gui.click.call_args_list if c.args[0] == 728]
        self.assertEqual(row_clicks, [call(728, y) for y in [290, 306, 322, 338, 354]])

    def test_requested_nested_loop_bounds(self):
        for total, outer_count, save_count in [(0, 0, 0), (1, 1, 1), (20, 1, 20), (21, 2, 21), (40, 2, 40), (41, 3, 41)]:
            with self.subTest(total=total), \
                 patch.object(era_download, "find_button_by_template", side_effect=lambda name, **kw: self.coords[name]) as finder, \
                 patch("builtins.print"):
                self.assertEqual(era_download.download_eras(self.gui, total), save_count)
                names = [c.args[0] for c in finder.call_args_list]
                self.assertEqual(names.count("received.png"), outer_count + save_count)
                self.assertEqual(names.count("next-page.png"), max(0, outer_count - 1))

    def test_twenty_one_rows_advance_only_after_twenty_saves(self):
        with patch.object(era_download, "find_button_by_template", side_effect=lambda name, **kw: self.coords[name]), \
             patch("builtins.print"):
            self.assertEqual(era_download.download_eras(self.gui, 21), 21)
        actions = self.gui.mock_calls
        transitions = [index for index, action in enumerate(actions) if action == call.click(500, 500)]
        self.assertEqual(len(transitions), 1)
        boundary = transitions[0]
        self.assertEqual(actions[:boundary].count(call.press("esc")), 20)
        self.assertEqual(actions[boundary + 1:].count(call.press("esc")), 1)
        self.assertEqual(actions[boundary + 1:boundary + 4],
                         [call.size(), call.click(100, 220), call.press("enter")])

    def test_waits_after_escape_and_refreshes_next_row_coordinates(self):
        returned = iter([None, None, (200, 300), (200, 300)])
        waiting_actions = []

        def find(name, **kwargs):
            if name == "received.png" and kwargs.get("retries") == 1:
                self.assertEqual(self.gui.mock_calls[-2:], [call.press("enter"), call.press("esc")])
                waiting_actions.append(list(self.gui.mock_calls))
                return next(returned)
            return self.coords[name]

        with patch.object(era_download, "find_button_by_template", side_effect=find):
            self.assertEqual(era_download.download_eras(self.gui, 2), 2)
        # Missing matches cause no clicks or keystrokes while waiting.
        self.assertEqual(waiting_actions[0], waiting_actions[1])
        self.assertEqual(waiting_actions[1], waiting_actions[2])
        self.assertEqual(self.sleep.call_args_list.count(call(0.5)), 2)
        self.assertIn(call(200, 336), self.gui.click.call_args_list)

    def test_interrupted_return_wait_does_not_advance(self):
        def find(name, **kwargs):
            if name == "received.png" and kwargs.get("retries") == 1:
                raise KeyboardInterrupt
            return self.coords[name]

        with patch.object(era_download, "find_button_by_template", side_effect=find):
            with self.assertRaises(KeyboardInterrupt):
                era_download.download_eras(self.gui, 21)
        self.assertEqual(self.gui.click.call_args_list, [call(100, 220), call(400, 400)])

    def test_waits_for_cancel_before_selecting_or_typing_filename(self):
        matches = iter([None, None, (450, 450)])

        def find(name, **kwargs):
            if name == "cancel.png":
                self.assertEqual(self.gui.mock_calls[-1], call.click(400, 400))
                self.gui.hotkey.assert_not_called()
                self.gui.write.assert_not_called()
                return next(matches)
            return self.coords[name]

        with patch.object(era_download, "find_button_by_template", side_effect=find):
            self.assertEqual(era_download.download_eras(self.gui, 1), 1)
        self.assertEqual(self.sleep.call_args_list.count(call(0.5)), 2)
        self.gui.hotkey.assert_called_once_with("ctrl", "a")
        self.gui.write.assert_called_once()
        self.assertNotIn(call(450, 450), self.gui.click.call_args_list)

    def test_interrupted_cancel_wait_never_types_filename(self):
        def find(name, **kwargs):
            if name == "cancel.png":
                raise KeyboardInterrupt
            return self.coords[name]

        with patch.object(era_download, "find_button_by_template", side_effect=find):
            with self.assertRaises(KeyboardInterrupt):
                era_download.download_eras(self.gui, 1)
        self.gui.hotkey.assert_not_called()
        self.gui.write.assert_not_called()
        self.assertEqual(self.gui.press.call_args_list, [call("enter")])

    def test_missing_view_stops_before_save_or_next_row(self):
        self.coords["view.png"] = None
        with patch.object(era_download, "find_button_by_template", side_effect=lambda name, **kw: self.coords[name]):
            with self.assertRaisesRegex(RuntimeError, "view.png"):
                era_download.download_eras(self.gui, 21)
        self.assertEqual(self.gui.mock_calls, [call.size(), call.click(100, 220), call.press("enter")])

    def test_missing_controls_stop_the_flow(self):
        for missing in ["received.png", "next-page.png"]:
            with self.subTest(missing=missing), \
                 patch.object(era_download, "find_button_by_template", side_effect=lambda name, **kw: None if name == missing else self.coords[name]):
                with self.assertRaisesRegex(RuntimeError, missing):
                    era_download.download_eras(self.gui, 21 if missing == "next-page.png" else 1)

    def test_missing_save_as_escapes_waits_and_continues_next_row(self):
        save_matches = iter([None, (400, 400)])
        received_matches = iter([None, (200, 300), (200, 300)])

        def find(name, **kwargs):
            if name == "save-as.png":
                return next(save_matches)
            if name == "received.png" and kwargs.get("retries") == 1:
                self.assertEqual(self.gui.mock_calls[-1], call.press("esc"))
                return next(received_matches)
            return self.coords[name]

        with patch.object(era_download, "find_button_by_template", side_effect=find) as finder:
            self.assertEqual(era_download.download_eras(self.gui, 2), 1)
        self.assertEqual(self.gui.mock_calls[:4],
                         [call.size(), call.click(100, 220), call.press("enter"), call.press("esc")])
        self.assertEqual(self.gui.click.call_args_list, [call(100, 220), call(200, 336), call(400, 400)])
        self.gui.write.assert_called_once()
        self.assertEqual([c.args[0] for c in finder.call_args_list].count("cancel.png"), 1)

    def test_skipped_saves_preserve_partial_page_bounds(self):
        for skipped_rows in [{1}, {20}, {21}, set(range(1, 22))]:
            with self.subTest(skipped_rows=skipped_rows):
                self.gui.reset_mock()
                attempted = 0

                def find(name, **kwargs):
                    nonlocal attempted
                    if name == "save-as.png":
                        attempted += 1
                        return None if attempted in skipped_rows else self.coords[name]
                    return self.coords[name]

                with patch.object(era_download, "find_button_by_template", side_effect=find), patch("builtins.print"):
                    self.assertEqual(era_download.download_eras(self.gui, 21), 21 - len(skipped_rows))
                self.assertEqual(attempted, 21)
                self.assertEqual(self.gui.click.call_args_list.count(call(500, 500)), 1)
                self.assertEqual(self.gui.write.call_count, 21 - len(skipped_rows))
                row_clicks = [c for c in self.gui.click.call_args_list if c.args[0] == 100]
                self.assertEqual(len(row_clicks), 21)
                self.assertEqual(row_clicks[-1], call(100, 220))

    def test_offscreen_row_never_clicked(self):
        self.gui.size.return_value = (1920, 210)
        with patch.object(era_download, "find_button_by_template", return_value=(100, 200)):
            with self.assertRaisesRegex(RuntimeError, "outside the screen"):
                era_download.download_eras(self.gui, 1)
        self.gui.click.assert_not_called()


if __name__ == "__main__":
    unittest.main()
