"""Greeting, weather report and optional radar, shown above the task list."""

from __future__ import annotations

from datetime import datetime

from pathlib import Path

from PIL import ImageOps
from rich.errors import MarkupError
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.color import Color
from textual.containers import Horizontal, Vertical
from textual.widgets import Static

from selforg.core import animations, radar, state, weather
from selforg.core.animations import Animation, condition_for
from selforg.core.radar import Radar
from selforg.screens.toolbar import Toolbar, ToolbarHost
from selforg.core.weather import Weather

RADAR_REFRESH_SECONDS = 10 * 60  # RainViewer publishes a new frame about every 10 minutes
# Below these sizes the radar hides itself automatically (your on/off choice is kept).
RADAR_MIN_PANEL_WIDTH = 50  # columns available in the left panel
RADAR_MIN_SCREEN_HEIGHT = 34  # terminal rows

# (start hour, greeting, subtitle). The latest entry whose start <= hour wins.
PERIODS = [
    (0, "Burning the midnight oil", "Don't forget to get some rest."),
    (5, "Good morning", "Let's make today count."),
    (12, "Good afternoon", "Keep the momentum going."),
    (17, "Good evening", "Time to wrap up and wind down."),
    (22, "Good night", "Plan tomorrow, then get some sleep."),
]


def greeting_for(hour: int, name: str = "") -> tuple[str, str]:
    period = next(p for p in reversed(PERIODS) if hour >= p[0])
    title = f"{period[1]}, {name}" if name else period[1]
    return title, period[2]


def render_weather(w: Weather) -> Text:
    if w.error:
        return Text(f"☁ {w.error}\nclick to retry", style="dim")
    text = Text()
    text.append(f"{w.symbol} ", style="bold yellow" if w.symbol == "☀" else "bold")
    text.append(f"{w.temp:.0f}°{w.unit}" if w.temp is not None else "—", style="bold")
    text.append(f"  {w.description}")
    if w.feels_like is not None and w.temp is not None and abs(w.feels_like - w.temp) >= 3:
        text.append(f" · feels {w.feels_like:.0f}°", style="dim")
    details = []
    if w.high is not None and w.low is not None:
        details.append(f"H {w.high:.0f}° L {w.low:.0f}°")
    if w.rain_chance is not None:
        details.append(f"{w.rain_chance}% rain")
    if details:
        text.append("\n" + " · ".join(details), style="dim")
    if w.place:
        text.append(f"\n{w.place}", style="dim italic")
    return text


def render_radar(result: Radar, width: int, height: int) -> Text:
    """Draw the radar, with a white 'you are here' dot in the center."""
    small = radar.compose(result.base, result.rain, width, height * 2)
    small.load()[width // 2, height] = (255, 255, 255)
    return image_to_text(small, width, height)


def image_to_text(img, width: int, height: int) -> Text:
    """Draw a width x (2*height) RGB image with '▀' half blocks:
    each terminal cell = top pixel (foreground) + bottom pixel (background)."""
    pix = img.load()
    text = Text()
    for row in range(height):
        for x in range(width):
            top, bottom = pix[x, row * 2], pix[x, row * 2 + 1]
            text.append("▀", style=f"rgb({top[0]},{top[1]},{top[2]}) on rgb({bottom[0]},{bottom[1]},{bottom[2]})")
        if row < height - 1:
            text.append("\n")
    return text


class WeatherAnimation(Static):
    """Looping animation for the current weather. Click to reload it from disk
    (handy while making your own). See core/animations.py for the lookup rules."""

    def __init__(self, user_dir: Path | None, **kwargs):
        super().__init__(**kwargs)
        self.user_dir = user_dir
        self.condition: str | None = None
        self.anim: Animation | None = None
        self.index = 0
        self._timer = None
        self._text_cache: dict[int, Text] = {}
        self._image_cache: dict[tuple[int, int, int], Text] = {}

    def play(self, condition: str, force: bool = False) -> None:
        if condition == self.condition and not force:
            return
        self.condition = condition
        try:
            self.anim = animations.load_animation(condition, self.user_dir)
        except Exception as err:  # a broken user file shouldn't crash the app
            self.anim = None
            self._stop()
            self.update(Text(f"Couldn't load the '{condition}' animation:\n{err}", style="dim red"))
            return
        if self.anim is None:  # no file of yours: draw the built-in scene to fill the box
            self.anim = animations.builtin(condition, self.size.width, self.size.height)
        self._text_cache.clear()
        self._image_cache.clear()
        # Transparent by default so the panel's gray shows through; a file may set its own.
        self.styles.background = None
        if self.anim.background:
            try:
                self.styles.background = Color.parse(self.anim.background)
            except Exception:
                pass
        where = f"your file: {self.anim.source}" if self.anim.source else "built-in"
        self.tooltip = f"Weather animation: {condition} ({where})\nClick to reload"
        self.index = 0
        self._advance()

    def _stop(self) -> None:
        if self._timer:
            self._timer.stop()
            self._timer = None

    def _advance(self) -> None:
        self._stop()
        if not self.anim or self.anim.frame_count == 0:
            return
        i = self.index % self.anim.frame_count
        self.update(self._frame(i))
        self.index = i + 1
        if self.anim.frame_count > 1:
            self._timer = self.set_timer(self.anim.delays[i], self._advance)

    def _frame(self, i: int) -> Text:
        anim = self.anim
        if anim.is_image:
            w, h = max(1, self.size.width), max(1, self.size.height)
            key = (i, w, h)
            if key not in self._image_cache:
                img = ImageOps.fit(anim.image_frames[i], (w, h * 2))
                self._image_cache[key] = image_to_text(img, w, h)
            return self._image_cache[key]
        if i not in self._text_cache:
            try:
                text = Text.from_markup(anim.text_frames[i])
            except MarkupError:
                text = Text(anim.text_frames[i])  # show it raw rather than failing
            # Pad lines to equal width so centering keeps the picture's shape.
            lines = text.split("\n")
            width = max((line.cell_len for line in lines), default=0)
            for line in lines:
                line.pad_right(width - line.cell_len)
            self._text_cache[i] = Text("\n").join(lines)
        return self._text_cache[i]

    def on_resize(self) -> None:
        self._image_cache.clear()
        if self.anim and self.anim.source is None and self.condition:
            # Built-in scenes are drawn for a specific size; redraw them to fill the new box.
            index = self.index
            self.anim = animations.builtin(self.condition, self.size.width, self.size.height)
            self._text_cache.clear()
            self.index = index
            self._advance()

    def on_click(self) -> None:
        if self.condition:
            self.play(self.condition, force=True)
            self.app.notify(f"Reloaded the '{self.condition}' animation", timeout=2)


class WeatherLine(Static):
    """Click to refresh."""

    def on_click(self) -> None:
        self.screen.query_one(GreetingHeader).refresh_weather()



class RadarView(Static):
    """Radar picture. Click to open the full interactive radar map in the browser."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.radar: Radar | None = None
        self.message = "Loading radar…"

    def show(self, result: Radar | None, message: str = "") -> None:
        if result is None and self.radar is not None:
            return  # keep showing the last good frame if a refresh fails
        self.radar, self.message = result, message
        if result:
            self.tooltip = (f"Radar at {result.time:%H:%M} (white dot = you)\n"
                            f"Click to open the full radar map · press w to hide\n{radar.ATTRIBUTION}")
        self.redraw()

    def redraw(self) -> None:
        w, h = self.size.width, self.size.height
        if self.radar is None or w < 4 or h < 2:
            self.update(Text(self.message, style="dim"))
        else:
            self.update(render_radar(self.radar, w, h))

    def on_resize(self) -> None:
        self.redraw()

    def on_click(self) -> None:
        if self.radar:
            self.app.open_url(self.radar.map_url())


class GreetingHeader(ToolbarHost, Vertical):
    DEFAULT_CSS = """
    GreetingHeader #dev-bar { height: 1; margin-bottom: 1; }
    GreetingHeader #dev-bar Toolbar { width: auto; margin: 0; }
    GreetingHeader #dev-label { color: $warning; width: 1fr; }
    GreetingHeader { height: auto; padding: 1 1 0 1; border-bottom: solid $panel-lighten-2; }
    GreetingHeader #greeting { text-style: bold; color: $accent; }
    GreetingHeader #subtitle { color: $text-muted; }
    GreetingHeader #wx-row { height: auto; margin: 1 0; }
    GreetingHeader #wx-left { width: 1fr; height: auto; }
    GreetingHeader WeatherLine { height: auto; }
    GreetingHeader WeatherLine:hover { background: $accent 15%; }
    GreetingHeader WeatherAnimation { height: 5; width: 1fr; text-align: center; }
    GreetingHeader WeatherAnimation.hidden { display: none; }
    GreetingHeader RadarView { width: 26; height: 8; margin-left: 1; }
    GreetingHeader RadarView.hidden { display: none; }
    """

    def __init__(self, name: str, location: str, unit: str, refresh_minutes: int,
                 animations_dir: Path | None = None, dev: bool = False, **kwargs):
        super().__init__(**kwargs)
        self.animations_dir = animations_dir
        self.dev = dev  # dev mode: preview every weather animation
        self.live_condition: str | None = None  # from the real weather
        self.dev_condition: str | None = None  # picked in dev mode; overrides live while set
        self.person = name
        self.location = location
        self.unit = unit
        self.refresh_minutes = refresh_minutes
        self.show_radar = bool(state.load_state().get("show_radar", True))
        self.lat: float | None = None
        self.lon: float | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="greeting")
        yield Static(id="subtitle")
        with Horizontal(id="wx-row"):
            with Vertical(id="wx-left"):
                line = WeatherLine("☁ Loading weather…", id="weather")
                line.tooltip = "Click to refresh the weather"
                yield line
                yield WeatherAnimation(self.animations_dir, id="wx-anim")
            yield RadarView(id="radar")
        if self.dev:
            with Horizontal(id="dev-bar"):
                yield Toolbar(
                    ("◀", "dev_cycle(-1)", "Previous weather animation (F7)"),
                    ("▶", "dev_cycle(1)", "Next weather animation (F8)"),
                    ("Live", "dev_live", "Back to the animation for the real weather (F9)"),
                )
                yield Static(" DEV · waiting for weather…", id="dev-label")

    def on_mount(self) -> None:
        if self.animations_dir is not None:
            try:
                animations.ensure_user_dir(self.animations_dir)
            except OSError:
                pass  # e.g. read-only vault; built-in animations still work
        self.update_greeting()
        self._apply_radar_visibility()
        self.set_interval(60, self.update_greeting)  # greeting changes as the day goes on
        self.refresh_weather()
        if self.refresh_minutes > 0:
            self.set_interval(self.refresh_minutes * 60, self.refresh_weather)
        self.set_interval(RADAR_REFRESH_SECONDS, self.refresh_radar)

    # ---- greeting ---------------------------------------------------------

    def update_greeting(self) -> None:
        now = datetime.now()
        title, subtitle = greeting_for(now.hour, self.person)
        self.query_one("#greeting", Static).update(title)
        self.query_one("#subtitle", Static).update(f"{now:%A, %B} {now.day} · {subtitle}")

    # ---- weather ----------------------------------------------------------

    def refresh_weather(self) -> None:
        self.fetch_weather()

    @work(thread=True, exclusive=True, group="weather")
    def fetch_weather(self) -> None:
        result = weather.get_weather(self.location, self.unit)
        self.app.call_from_thread(self._show_weather, result)

    def _show_weather(self, w: Weather) -> None:
        self.query_one("#weather", Static).update(render_weather(w))
        if not w.error:
            self.live_condition = condition_for(w.code, w.is_day)
            if self.dev_condition is None:  # don't override a dev-mode preview
                self.query_one(WeatherAnimation).play(self.live_condition)
            self._update_dev_label()
        first_location = self.lat is None and w.lat is not None
        if w.lat is not None:
            self.lat, self.lon = w.lat, w.lon
        if first_location:
            self.refresh_radar()  # the radar needs the location the weather lookup found
        elif w.error and self.lat is None:
            self.query_one(RadarView).show(None, "No location yet")

    # ---- dev mode: preview animations --------------------------------------

    def action_dev_cycle(self, delta: int) -> None:
        conditions = animations.CONDITIONS
        current = self.dev_condition or self.live_condition or conditions[0]
        i = conditions.index(current) if current in conditions else -1
        self.dev_condition = conditions[(i + delta) % len(conditions)]
        self.query_one(WeatherAnimation).play(self.dev_condition, force=True)
        self._update_dev_label()

    def action_dev_live(self) -> None:
        self.dev_condition = None
        if self.live_condition:
            self.query_one(WeatherAnimation).play(self.live_condition, force=True)
        self._update_dev_label()

    def _update_dev_label(self) -> None:
        if not self.dev:
            return
        anim = self.query_one(WeatherAnimation).anim
        source = "your file" if anim and anim.source else "built-in"
        conditions = animations.CONDITIONS
        if self.dev_condition:
            n = conditions.index(self.dev_condition) + 1
            text = f" DEV · previewing {self.dev_condition} ({n}/{len(conditions)}, {source})"
        else:
            text = f" DEV · live: {self.live_condition or '…'} ({source})"
        self.query_one("#dev-label", Static).update(text)

    # ---- radar ------------------------------------------------------------

    def toggle_radar(self) -> None:
        self.show_radar = not self.show_radar
        state.save_state("show_radar", self.show_radar)
        self._apply_radar_visibility()
        if self.show_radar and self.query_one(RadarView).radar is None:
            self.refresh_radar()

    def _too_small(self) -> bool:
        """The radar would crowd out the weather text or the task list."""
        return self.size.width < RADAR_MIN_PANEL_WIDTH or self.app.size.height < RADAR_MIN_SCREEN_HEIGHT

    def _apply_radar_visibility(self) -> None:
        too_small = self._too_small()
        self.query_one(RadarView).set_class(not self.show_radar or too_small, "hidden")
        # In a short window the animation would squeeze the task list too.
        self.query_one(WeatherAnimation).set_class(self.app.size.height < RADAR_MIN_SCREEN_HEIGHT, "hidden")

    def on_resize(self) -> None:
        self._apply_radar_visibility()

    def refresh_radar(self) -> None:
        if self.show_radar and self.lat is not None:
            view = self.query_one(RadarView)
            aspect = max(view.size.width, 26) / (max(view.size.height, 8) * 2)
            self.fetch_radar(self.lat, self.lon, aspect)

    @work(thread=True, exclusive=True, group="radar")
    def fetch_radar(self, lat: float, lon: float, aspect: float) -> None:
        try:
            result, message = radar.fetch_radar(lat, lon, aspect=aspect), ""
        except Exception:  # network/decoding problems shouldn't crash the app
            result, message = None, "Radar unavailable\n(offline?)"
        self.app.call_from_thread(self.query_one(RadarView).show, result, message)
