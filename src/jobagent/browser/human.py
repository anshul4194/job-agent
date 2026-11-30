"""Human-paced browsing: random pauses, small cursor moves, gradual scrolling.

Every helper takes the Playwright page. `pause()` is the one place that sleeps,
so tests set `human.FAST = True` to skip waiting.
"""

from __future__ import annotations

import random
import time

FAST = False  # tests flip this to skip sleeps


def pause(low: float = 2.0, high: float = 7.0) -> None:
    """The standard 2 to 7 second wait between actions."""
    if not FAST:
        time.sleep(random.uniform(low, high))


def short_pause() -> None:
    pause(0.4, 1.4)


def read_pause(text: str) -> None:
    """Linger roughly as long as a quick skim of `text` would take (capped at 12 s)."""
    pause(1.5, min(12.0, 2.5 + len(text) / 900))


def wiggle(page) -> None:
    """A few small mouse moves somewhere in the middle of the window."""
    vp = page.viewport_size or {"width": 1280, "height": 800}
    for _ in range(random.randint(1, 3)):
        page.mouse.move(
            random.uniform(vp["width"] * 0.2, vp["width"] * 0.8),
            random.uniform(vp["height"] * 0.2, vp["height"] * 0.8),
            steps=random.randint(5, 15),
        )
        short_pause()


def scroll(page, times: int = 3) -> None:
    """Scroll down in uneven steps, sometimes nudging back up, like someone reading."""
    for _ in range(times):
        page.mouse.wheel(0, random.randint(350, 900))
        pause(1.2, 3.5)
        if random.random() < 0.2:
            page.mouse.wheel(0, -random.randint(80, 250))
            short_pause()
