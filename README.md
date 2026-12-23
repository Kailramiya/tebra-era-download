# Tebra ERA Download

Requires Python 3.10+ and an interactive desktop session with Tebra open.

1. Install dependencies: `python -m pip install -r requirements.txt`.
2. Add `practice-home.png`, `era.png`, `look-for.png`, `showing.png`, `received.png`,
   `view.png`, `save-as.png`, `cancel.png`, and `next-page.png` to `images/`.
   Use tightly cropped screenshots matching your display scaling.
3. Set `START_DATE` and `END_DATE` in `.env` using `MM/DD/YYYY`.
4. Set `TEBRA_LICENSE_EMAIL` and `TEBRA_LICENSE_KEY` in `.env`. The license
   must allow `tebra-era-download`. `BEDROCK_PROXY_URL` defaults to
   `https://botsmanager.quickintell.com`, the same service used by Medicare.
5. Run `python main.py` with Tebra visible.

The bot validates the dates and image files before interacting with the desktop.
It waits until `practice-home.png` appears, then clicks `era.png` once.
For each date, including both endpoints, it finds `look-for.png` and clicks
30 pixels right of its matched center, at the same Y coordinate. It selects
the existing field text with Ctrl+A, types the date, presses Tab, types `rec`,
presses Enter, presses Tab, and presses Enter again.

After each date search, the bot waits for `showing.png` (up to 60 scans, 0.5 seconds
apart). If the counter is not found, the date is recorded as skipped in
`results.json` and the bot moves to the next date without calling Bedrock or
attempting downloads. A missing counter on the final date ends the loop normally.
Missing template files, screenshot failures, and Bedrock errors still stop the bot.
This template contains only the static Showing label. Starting at its
top-left, the bot captures exactly **200 x 25 pixels**, without resizing, and saves
the PNG in `screenshots/`. Crop bounds use the full screenshot's pixel dimensions,
not the desktop size reported by PyAutoGUI, to avoid coordinate mismatches.
At the right or bottom edge, the crop shifts inward while retaining its full size
and the Showing label. The match, screenshot size, and crop box are logged.
It sends those same PNG bytes to Bedrock Nova Pro to
read the integer after `of` (for example, `Showing: 1-20 of 2,987` produces `2987`).
An unreadable, clipped, or invalid answer stops the flow instead of assuming zero.
Each successful date's total and screenshot path are saved to `results.json`;
that file represents the latest run, updated after each successful extraction.

For each date's total, the download flow follows these requested nested loops:

- Outer loop: `1` through `ceil(showing_total / 20)`, inclusive.
- Inner loop: `i = 1` through `min(20, remaining_records)`, inclusive, on each page.

At the start of each outer iteration, locate `received.png`. Each inner iteration
clicks `(received_x, received_y + 20 + (i - 1) * 16)`, presses Enter, and requires `view.png`
to appear. If it does not appear, the entire bot stops. Otherwise, click
`save-as.png`, wait for `cancel.png` to appear, replace the filename with
`YYYYMMDD_HHMMSS_microseconds`, press
Enter, and press Esc before incrementing `i`.
The Cancel image confirms the Save As dialog is visible; it is not clicked.
While waiting, the bot polls every 0.5 seconds and sends no keys. Filename entry
starts only after Cancel appears and the existing one-second typing-step wait.
After Enter → Esc, the bot waits for `received.png` to reappear, polling every
0.5 seconds. It sends no clicks or keys while waiting and uses the returned
coordinates for the next row. This wait also runs after the final row before
changing pages or dates. Press Ctrl+C to stop if the list does not return.
An additional one-second wait precedes each save step: finding/clicking Save As,
Ctrl+A and filename entry, and the Enter → Esc sequence. The existing 0.5-second
action pauses and 0.02-second character interval remain in effect.
If `save-as.png` is not found after its retries, the bot presses Esc, waits for
`received.png`, and continues to the next row without entering a filename.
Skipped rows are not counted in `save_sequences_completed`, but still count
toward the page's row limit. Missing initial Received or Next Page controls stop
the bot.

After the inner loop finishes, click `next-page.png` once if another page remains.
There is no Next Page search or click after the final page. For example, a total
of 21 processes 20 rows, clicks Next Page once, then processes 1 row. A total of
zero skips the download flow. The next date starts only after both loops finish.
`save_sequences_completed` is recorded after the date's loops complete.

Bedrock uses Medicare's licensed proxy contract: `X-License-Key`,
`X-License-Email`, and `X-Bot-Name` headers, base64-wrapped image bytes, and
`amazon.nova-pro-v1:0`. License activation happens before desktop actions, with
one refresh/retry on an HTTP 401. No direct AWS credentials are required.

Clicks and key presses retain 0.5-second pauses. Dates, `rec`, and filenames
use a shorter 0.02-second delay per character. Image matching uses
PyAutoGUI `locateOnScreen` with confidence 0.80, as in the Medicare bot.
ERA and Look For searches retry five times; a missing control stops the flow.
Press Ctrl+C in the terminal or move the mouse to a screen corner to stop.

The save sequence uses the dialog's current destination and default file type.
It does not yet verify that files were written to disk.
