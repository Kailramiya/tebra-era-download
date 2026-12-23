"""Run the requested nested ERA row/save sequence for one date."""

from datetime import datetime
import time

from image_finder import find_button_by_template


ACTION_DELAY = 0.5
TYPING_INTERVAL = 0.02
SAVE_STEP_DELAY = 1.0
PAGE_SIZE = 20
ROW_SPACING = 16
FIRST_ROW_OFFSET = 20


def require_template(filename: str) -> tuple[int, int]:
    coords = find_button_by_template(filename, retry_delay=ACTION_DELAY)
    if coords is None:
        raise RuntimeError(f"{filename} was not found; stopping the bot.")
    return coords


def wait_for_template(filename: str) -> tuple[int, int]:
    """Wait for a screen to be ready without sending clicks or keystrokes."""
    print(f"Waiting for {filename}. Press Ctrl+C to stop.")
    while True:
        coords = find_button_by_template(filename, retries=1, retry_delay=0)
        if coords is not None:
            return coords
        time.sleep(ACTION_DELAY)


def download_eras(gui, showing_total: int) -> int:
    """Return the number of completed save sequences, not verified files.

    Process up to 20 remaining rows per page. Click Next Page only after
    finishing the inner loop, and only when another page remains.
    """
    if type(showing_total) is not int or showing_total < 0:
        raise ValueError("showing_total must be a non-negative integer.")
    gui.FAILSAFE = True
    gui.PAUSE = ACTION_DELAY
    page_count = (showing_total + PAGE_SIZE - 1) // PAGE_SIZE
    completed = 0
    for page in range(1, page_count + 1):
        # Skipped rows still consume a position in the results, not a save count.
        rows_per_iteration = min(PAGE_SIZE, showing_total - (page - 1) * PAGE_SIZE)
        coords = require_template("received.png")
        for i in range(1, rows_per_iteration + 1):
            x = coords[0]
            y = coords[1] + FIRST_ROW_OFFSET + (i - 1) * ROW_SPACING
            screen_width, screen_height = gui.size()
            if not (0 <= x < screen_width and 0 <= y < screen_height):
                raise RuntimeError(f"ERA row {i} is outside the screen; stopping the bot.")
            print(f"ERA outer iteration {page}/{page_count}, row {i}/{rows_per_iteration}")
            gui.click(x, y)
            gui.press("enter")
            require_template("view.png")
            time.sleep(SAVE_STEP_DELAY)
            save_coords = find_button_by_template("save-as.png", retry_delay=ACTION_DELAY)
            if save_coords is None:
                print(f"Skipping page {page}, row {i}: save-as.png was not found.")
                gui.press("esc")
                coords = wait_for_template("received.png")
                continue
            gui.click(*save_coords)
            wait_for_template("cancel.png")
            time.sleep(SAVE_STEP_DELAY)
            # Include seconds and microseconds so separate saves have distinct names.
            filename = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            gui.hotkey("ctrl", "a")
            gui.write(filename, interval=TYPING_INTERVAL)
            time.sleep(SAVE_STEP_DELAY)
            gui.press("enter")
            gui.press("esc")
            coords = wait_for_template("received.png")
            completed += 1
            print(f"Completed save sequence: {filename}")
        if page < page_count:
            gui.click(*require_template("next-page.png"))
    return completed
