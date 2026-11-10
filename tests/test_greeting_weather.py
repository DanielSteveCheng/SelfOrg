from datetime import datetime

import pytest
from PIL import Image

from selforg.config import Config, load_config, write_config
from selforg.core import radar, state, weather
from selforg.core.weather import Place, Weather
from selforg.screens.greeting import greeting_for, render_radar, render_weather


@pytest.mark.parametrize("hour, expected", [
    (2, "Burning the midnight oil, Daniel"),
    (5, "Good morning, Daniel"),
    (11, "Good morning, Daniel"),
    (12, "Good afternoon, Daniel"),
    (17, "Good evening, Daniel"),
    (22, "Good night, Daniel"),
])
def test_greeting_by_hour(hour, expected):
    assert greeting_for(hour, "Daniel")[0] == expected


def test_greeting_without_name():
    assert greeting_for(9)[0] == "Good morning"


def test_render_weather():
    w = Weather(place="Raleigh, NC", temp=44.2, feels_like=40, code=0, is_day=False,
                high=70, low=40, rain_chance=10)
    assert render_weather(w).plain == "☾ 44°F  Clear · feels 40°\nH 70° L 40° · 10% rain\nRaleigh, NC"
    assert "click to retry" in render_weather(Weather(error="offline")).plain


def test_weather_parsing(monkeypatch):
    payload = {"current": {"temperature_2m": 20.0, "apparent_temperature": 18.0, "weather_code": 63, "is_day": 1},
               "daily": {"temperature_2m_max": [22], "temperature_2m_min": [12],
                         "precipitation_probability_max": [80]}}
    monkeypatch.setattr(weather, "_get_json", lambda url, timeout=8: payload)
    w = weather.fetch_weather(Place(1, 2, "Here"), "celsius")
    assert (w.temp, w.description, w.symbol, w.high, w.rain_chance, w.unit, w.lat) == (20.0, "Rain", "☂", 22, 80, "C", 1)


def test_resolve_place(monkeypatch):
    assert weather.resolve_place("35.5, -78.25") == Place(35.5, -78.25, "35.5, -78.25")
    results = {"results": [
        {"name": "Raleigh", "admin1": "Mississippi", "country": "United States", "latitude": 1, "longitude": 1},
        {"name": "Raleigh", "admin1": "North Carolina", "country": "United States", "latitude": 35.8, "longitude": -78.6},
    ]}
    monkeypatch.setattr(weather, "_get_json", lambda url, timeout=8: results)
    assert weather.resolve_place("Raleigh, NC").label == "Raleigh, North Carolina"  # 'NC' picks the right one


def test_offline_weather_never_raises(monkeypatch):
    def boom(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(weather, "_get_json", boom)
    assert weather.get_weather("Raleigh").error


def test_radar_compose_and_render():
    base = Image.new("RGB", (64, 40), (40, 40, 40))
    rain = Image.new("RGBA", (64, 40), (0, 0, 0, 0))
    rain.paste((0, 200, 0, 255), (0, 0, 8, 8))  # small storm in the corner
    small = radar.compose(base, rain, 8, 8)
    assert small.getpixel((0, 0))[1] > 150  # still clearly green after shrinking
    r = radar.Radar(base, rain, datetime(2026, 11, 10), 35.0, -78.0)
    text = render_radar(r, 8, 4)
    assert text.plain.count("▀") == 32 and "rainviewer.com" in r.map_url()


def test_state_roundtrip(tmp_path):
    path = tmp_path / "state.json"
    assert state.load_state(path) == {}
    state.save_state("show_radar", False, path)
    assert state.load_state(path) == {"show_radar": False}


def test_config_roundtrip_and_old_files(tmp_path):
    path = tmp_path / "config.toml"
    write_config(Config(vault=tmp_path / "v", name="Daniel", weather_location="Raleigh, NC"), path)
    cfg = load_config(path)
    assert (cfg.name, cfg.weather_location, cfg.temperature_unit) == ("Daniel", "Raleigh, NC", "fahrenheit")
    # An older config without the new keys still loads, with defaults.
    path.write_text('vault = "C:/x"\nstock_refresh_seconds = "oops"\n', encoding="utf-8")
    cfg = load_config(path)
    assert cfg.name == "" and cfg.stock_refresh_seconds == 60 and cfg.weather_refresh_minutes == 30


# ---- weather animations -------------------------------------------------------

from selforg.core import animations as anim  # noqa: E402


@pytest.mark.parametrize("code, is_day, name", [
    (0, True, "clear-day"), (1, False, "clear-night"), (2, False, "partly-cloudy-night"), (3, True, "cloudy"),
    (45, True, "fog"), (53, True, "drizzle"), (63, True, "rain"), (82, True, "heavy-rain"),
    (75, True, "snow"), (95, False, "thunderstorm"), (None, True, "cloudy"),
])
def test_condition_mapping(code, is_day, name):
    assert anim.condition_for(code, is_day) == name


def test_every_condition_has_a_builtin_that_fills_the_box():
    from rich.text import Text
    for name in anim.CONDITIONS:
        for w, h in ((26, 5), (60, 5), (14, 3)):
            a = anim.builtin(name, w, h)
            assert a.source is None and a.frame_count > 1 and a.background is None, name
            for frame in a.text_frames[:3]:
                lines = Text.from_markup(frame).plain.split("\n")
                assert len(lines) == h and all(len(line) == w for line in lines), (name, w, h)


def test_user_files_override_and_fallback(tmp_path):
    (tmp_path / "rain.txt").write_text("# fps: 2\n# background: #000000\nA\n---\nB\n", encoding="utf-8")
    a = anim.load_animation("rain", tmp_path)
    assert (a.source, a.text_frames, a.delays, a.background) == (tmp_path / "rain.txt", ["A", "B"], [0.5, 0.5], "#000000")
    # the user's rain file also covers heavy rain / thunderstorms...
    assert anim.load_animation("heavy-rain", tmp_path).source == tmp_path / "rain.txt"
    assert anim.load_animation("thunderstorm", tmp_path).source == tmp_path / "rain.txt"
    # ...but not unrelated conditions (None = use the built-in scene)
    assert anim.load_animation("snow", tmp_path) is None
    # a GIF beats a .txt for the same condition
    frames = [Image.new("RGB", (4, 4), c) for c in ((255, 0, 0), (0, 255, 0))]
    frames[0].save(tmp_path / "rain.gif", save_all=True, append_images=frames[1:], duration=250, loop=0)
    a = anim.load_animation("rain", tmp_path)
    assert a.is_image and a.frame_count == 2 and a.delays == [0.25, 0.25]


def test_export_builtins(tmp_path):
    from selforg.core.builtin_animations import export
    paths = export(tmp_path, 40, 5)
    assert sorted(p.stem for p in paths) == sorted(anim.CONDITIONS)
    a = anim.load_animation("snow", tmp_path)  # an exported file loads like any user file
    assert a.source == tmp_path / "snow.txt" and a.frame_count > 1


def test_user_readme_created_once(tmp_path):
    d = tmp_path / "_animations"
    anim.ensure_user_dir(d)
    text = (d / "README.md").read_text(encoding="utf-8")
    assert "thunderstorm" in text and "--- " not in text.splitlines()[0]
    (d / "README.md").write_text("mine", encoding="utf-8")
    anim.ensure_user_dir(d)
    assert (d / "README.md").read_text(encoding="utf-8") == "mine"  # never overwritten
