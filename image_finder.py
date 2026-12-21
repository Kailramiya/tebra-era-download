"""Medicare-style PyAutoGUI image template matching for Tebra."""

from pathlib import Path
import time


IMAGES_DIR = Path(__file__).resolve().parent / "images"
DEFAULT_TEMPLATE_THRESHOLD = 0.80
DEFAULT_TEMPLATE_RETRIES = 5
DEFAULT_TEMPLATE_RETRY_DELAY = 0.5


def resolve_reference_path(reference_filename: str) -> Path | None:
    """Resolve an explicit path or a case-insensitive filename in images/."""
    for path in (Path(reference_filename), IMAGES_DIR / reference_filename):
        if path.is_file():
            return path
    if IMAGES_DIR.is_dir():
        for path in IMAGES_DIR.iterdir():
            if path.is_file() and path.name.casefold() == Path(reference_filename).name.casefold():
                return path
    return None


def find_button_by_template(
    reference_filename: str,
    *,
    threshold: float = DEFAULT_TEMPLATE_THRESHOLD,
    retries: int = DEFAULT_TEMPLATE_RETRIES,
    retry_delay: float = DEFAULT_TEMPLATE_RETRY_DELAY,
    region: tuple[int, int, int, int] | None = None,
) -> tuple[int, int] | None:
    """Return the matched image center using the Medicare matching method."""
    import pyautogui

    path = resolve_reference_path(reference_filename)
    if path is None:
        raise FileNotFoundError(f"Missing image template: {IMAGES_DIR / reference_filename}")

    for attempt in range(retries):
        try:
            match = pyautogui.locateOnScreen(str(path), confidence=threshold, region=region)
        except pyautogui.ImageNotFoundException:
            match = None
        # Other errors, including the mouse-corner failsafe, stop the bot.
        if match is not None:
            left, top, width, height = match
            center = (int(left) + int(width / 2), int(top) + int(height / 2))
            print(f"Matched {reference_filename} at {center}")
            return center
        if attempt + 1 < retries:
            time.sleep(retry_delay)
    return None
