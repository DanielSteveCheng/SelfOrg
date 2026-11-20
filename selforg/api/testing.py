"""Offline stand-ins for the network and Claude, for UI tests (python -m selforg.api --fake-network).
Never used in normal runs."""

from __future__ import annotations

from datetime import datetime

from PIL import Image

from selforg.core import canvas, claude, radar, stocks, transcribe, weather


def install() -> None:
    install_claude()
    install_transcriber()
    canvas.fetch_json = fake_canvas
    weather.get_weather = lambda location, unit="fahrenheit": weather.Weather(
        place="Testville", temp=61, feels_like=60, code=2, high=66, low=48, rain_chance=10, unit="F",
        lat=35.78, lon=-78.64)
    stocks.fetch_quote = lambda symbol, timeout=8: stocks.Quote(
        symbol, price=101.5, prev_close=100.0, name=symbol, closes=[100, 100.4, 99.8, 100.9, 101.5])
    radar.fetch_radar = lambda lat, lon, span_px=256, aspect=1.5: radar.Radar(
        Image.new("RGB", (span_px, int(span_px / aspect)), (30, 32, 40)),
        Image.new("RGBA", (span_px, int(span_px / aspect)), (0, 0, 0, 0)), datetime.now(), lat, lon)


def fake_claude(prompt: str, *, stdin: str, system_prompt: str, model: str = "sonnet", json_schema=None, **_):
    """Instant, fixed answers: a 2-card deck for schemas, otherwise a small Markdown note."""
    if json_schema is not None and "change_search" in json_schema.get("properties", {}):  # Ask
        if "search everything" in stdin.rsplit("Question:", 1)[-1].lower():  # the student asks to widen it
            return claude.ClaudeResult("", structured={"answer": "Searching everything.", "change_search": True,
                                                       "search_folders": []})
        return claude.ClaudeResult("", structured={"answer": "From your notes: a **tidy** point [1].",
                                                   "change_search": False})
    if json_schema is not None:
        return claude.ClaudeResult("", structured={"title": "Test deck", "cards": [
            {"front": "What is a test?", "back": "A check."}, {"front": "Fake?", "back": "Yes."}]})
    return claude.ClaudeResult("# Organized\n\n- A **tidy** point [1]\n")


def install_claude() -> None:
    claude.ask = fake_claude


def fake_canvas(url: str, token: str):
    """One weighted course with an exam and homework; an empty planner."""
    if "/assignment_groups" in url:
        return [
            {"name": "Exams", "position": 1, "group_weight": 60, "assignments": [
                {"name": "Midterm", "points_possible": 100, "submission": {"score": 92}}]},
            {"name": "Homework", "position": 2, "group_weight": 40, "rules": {"drop_lowest": 1}, "assignments": [
                {"name": "HW1", "points_possible": 10, "submission": {"score": 8}},
                {"name": "HW2", "points_possible": 10, "submission": {"score": None}}]},
        ], None
    if "/courses" in url:
        return [{"id": 42, "name": "Data Structures", "course_code": "CS 201", "apply_assignment_group_weights": True,
                 "enrollments": [{"type": "student", "computed_current_score": 87.2, "computed_current_grade": "B+"}]}], None
    return [], None  # planner items


class FakeTranscriber:
    """Says what it heard: one line per piece, with the piece's length (no model, instant)."""
    device, name = "fake", "fake"

    def transcribe(self, audio, offset: float = 0.0, prompt: str = ""):
        seconds = len(audio) / transcribe.SAMPLE_RATE
        return [transcribe.Segment(offset, offset + seconds, f"Heard {seconds:.0f} seconds of audio.")]


def install_transcriber() -> None:
    transcribe.available = lambda: True
    transcribe.load_model = lambda model_name="": _set_fake()
    transcribe.loaded = lambda: _fake


_fake = None


def _set_fake():
    global _fake
    _fake = FakeTranscriber()
    return _fake
