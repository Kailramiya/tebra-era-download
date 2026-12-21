"""Run the requested nested ERA row/save sequence for one date."""

from datetime import datetime

from image_finder import find_button_by_template


ACTION_DELAY = 0.5
TYPING_INTERVAL = 0.02
PAGE_SIZE = 20
ROW_SPACING = 17


def require_template(filename: str) -> tuple[int, int]:
    coords = find_button_by_template(filename, retry_delay=ACTION_DELAY)
    if coords is None:
        raise RuntimeError(f"{filename} was not found; stopping the bot.")
    return coords


def download_eras(gui, showing_total: int) -> int:
    """Return the number of completed save sequences, not verified files.

    Follow the requested bounds literally: pages 1..ceil(total/20), and
    rows 1..min(20,total) on every outer iteration. Next Page is clicked
    after each row's save, including the final row.
    """
    if type(showing_total) is not int or showing_total < 0:
        raise ValueError("showing_total must be a non-negative integer.")
    gui.FAILSAFE = True
    gui.PAUSE = ACTION_DELAY
    page_count = (showing_total + PAGE_SIZE - 1) // PAGE_SIZE
    rows_per_iteration = min(PAGE_SIZE, showing_total)
    completed = 0
    for page in range(1, page_count + 1):
        coords = require_template("received.png")
        for i in range(1, rows_per_iteration + 1):
            ROW_SPACING = 16
            x,y = coords[1] + 20 + (i - 1) * ROW_SPACING
            gui.click(coords[0], y)
            screen_width, screen_height = gui.size()
            if not (0 <= x < screen_width and 0 <= y < screen_height):
                raise RuntimeError(f"ERA row {i} is outside the screen; stopping the bot.")
            print(f"ERA outer iteration {page}/{page_count}, row {i}/{rows_per_iteration}")
            gui.click(x, y)
            gui.press("enter")
            require_template("view.png")
            gui.click(*require_template("save-as.png"))
            # Include seconds and microseconds so separate saves have distinct names.
            filename = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            gui.hotkey("ctrl", "a")
            gui.write(filename, interval=TYPING_INTERVAL)
            gui.press("enter")
            gui.press("esc")
            gui.click(*require_template("next-page.png"))
            completed += 1
            print(f"Completed save sequence: {filename}")
    return completed
