"""Open Tebra ERA and search each configured date, inclusive."""

from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import time

from image_finder import find_button_by_template, resolve_reference_path
from bedrock_client import BedrockClient, DEFAULT_PROXY_URL
from showing_total import ShowingNotFoundError, read_showing_total
from era_download import download_eras


PROJECT_DIR = Path(__file__).resolve().parent
IMAGES_DIR = PROJECT_DIR / "images"
ACTION_DELAY = 0.5
TYPING_INTERVAL = 0.02
REQUIRED_IMAGES = (
    "practice-home.png", "era.png", "look-for.png", "showing.png",
    "received.png", "view.png", "save-as.png", "cancel.png", "next-page.png",
)
RESULTS_PATH = PROJECT_DIR / "results.json"


def load_settings(env_path: Path = PROJECT_DIR / ".env") -> dict[str, str]:
    """Read the local configuration without modifying the process environment."""
    settings = {}
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator:
                raise ValueError(f"Invalid .env setting: {line!r}; expected KEY=value")
            settings[key.strip()] = value.strip().strip("\"'")
    return {**settings, **os.environ}


def load_date_range(env_path: Path = PROJECT_DIR / ".env") -> tuple[date, date]:
    """Read MM/DD/YYYY dates; process environment values override the file."""
    settings = load_settings(env_path)
    dates = []
    for key in ("START_DATE", "END_DATE"):
        value = os.environ.get(key, settings.get(key, "")).strip()
        if not value:
            raise ValueError(f"Set {key} in {env_path} using MM/DD/YYYY.")
        try:
            dates.append(datetime.strptime(value, "%m/%d/%Y").date())
        except ValueError as exc:
            raise ValueError(f"{key} must be a valid date in MM/DD/YYYY format.") from exc
    start, end = dates
    if start > end:
        raise ValueError("START_DATE must be on or before END_DATE.")
    return start, end


def wait_for_practice_home() -> None:
    """Keep polling until the practice home image is visible."""
    print("Waiting for practice-home.png. Press Ctrl+C to stop.")
    while find_button_by_template("practice-home.png", retries=1, retry_delay=0) is None:
        time.sleep(ACTION_DELAY)


def click_template(gui, filename: str, *, x_offset: int = 0) -> None:
    position = find_button_by_template(filename, retry_delay=ACTION_DELAY)
    if position is None:
        raise RuntimeError(f"{filename} was not found on screen; stopping before typing.")
    gui.click(position[0] + x_offset, position[1])


def run_date_flow(gui, start: date, end: date, client: BedrockClient) -> list[dict]:
    """Run the requested key sequence once for each date, including both ends."""
    # PyAutoGUI pauses after every action; write's interval also spaces characters.
    gui.FAILSAFE = True
    gui.PAUSE = ACTION_DELAY
    wait_for_practice_home()
    click_template(gui, "era.png")
    current = start
    results = []
    while True:
        date_text = current.strftime("%m/%d/%Y")
        print(f"Processing {date_text}")
        click_template(gui, "look-for.png", x_offset=50)
        gui.hotkey("ctrl", "a")
        gui.write(date_text, interval=TYPING_INTERVAL)
        gui.press("tab")
        gui.write("rec", interval=TYPING_INTERVAL)
        gui.press("enter")
        gui.press("tab")
        gui.press("enter")
        try:
            result = read_showing_total(gui, client, current.isoformat())
        except ShowingNotFoundError:
            print(f"Skipping {date_text}: showing.png was not found.")
            results.append({
                "date": date_text,
                "status": "skipped",
                "reason": "showing.png not found",
            })
        else:
            results.append({"date": date_text, **result})
            RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
            results[-1]["save_sequences_completed"] = download_eras(gui, result["total"])
        RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        if current == end:
            break
        current += timedelta(days=1)
    print(f"Date searches and ERA save sequences completed. Results: {RESULTS_PATH}")
    return results


def main() -> None:
    start, end = load_date_range()
    missing = [name for name in REQUIRED_IMAGES if resolve_reference_path(name) is None]
    if missing:
        raise FileNotFoundError(f"Add these templates to {IMAGES_DIR}: {', '.join(missing)}")
    settings = load_settings()
    client = BedrockClient(
        settings.get("TEBRA_LICENSE_EMAIL", ""),
        settings.get("TEBRA_LICENSE_KEY", ""),
        settings.get("BEDROCK_PROXY_URL", DEFAULT_PROXY_URL),
    )
    client.activate()
    import pyautogui

    run_date_flow(pyautogui, start, end, client)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped by user.")
    except Exception as exc:
        raise SystemExit(f"Bot stopped: {exc}") from exc
