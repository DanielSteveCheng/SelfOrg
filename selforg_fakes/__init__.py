"""Offline stand-ins for the network, Claude and speech-to-text, for tests and UI tests
(`python -m selforg.api --fake-network`). Kept outside the `selforg` package: the installer never
ships it, so an installed app can't be switched to fake data."""

from __future__ import annotations

import re
from datetime import datetime

from PIL import Image

from selforg.core import calendar_sync, canvas, claude, feed, radar, stocks, transcribe, weather


def install() -> None:
    install_claude()
    install_transcriber()
    canvas.fetch_json = fake_canvas
    calendar_sync.fetch_ics = fake_ics
    feed.sources.http_get = fake_feed_get  # (patched where the searches look it up)
    weather.get_weather = lambda location, unit="fahrenheit": weather.Weather(
        place="Testville", temp=61, feels_like=60, code=2, high=66, low=48, rain_chance=10, unit="F",
        lat=35.78, lon=-78.64)
    stocks.fetch_quote = lambda symbol, timeout=8: stocks.Quote(
        symbol, price=101.5, prev_close=100.0, name=symbol, closes=[100, 100.4, 99.8, 100.9, 101.5])
    radar.fetch_radar = lambda lat, lon, span_px=256, aspect=1.5: radar.Radar(
        Image.new("RGB", (span_px, int(span_px / aspect)), (30, 32, 40)),
        Image.new("RGBA", (span_px, int(span_px / aspect)), (0, 0, 0, 0)), datetime.now(), lat, lon)


def fake_ics(url: str, timeout: float = 20) -> bytes:
    """A subscribed calendar with one event today."""
    day = datetime.now().strftime("%Y%m%d")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "BEGIN:VEVENT", "UID:fake@calendar", "SUMMARY:Team sync",
             f"DTSTART:{day}T100000", f"DTEND:{day}T110000", "END:VEVENT", "END:VCALENDAR", ""]
    return "\r\n".join(lines).encode()


def fake_claude(prompt: str, *, stdin: str, system_prompt: str, model: str = "sonnet", json_schema=None,
                purpose: str = "", **_):
    """Instant, fixed answers, chosen by `purpose` (which feature is asking); otherwise a 2-card deck
    for a JSON schema, or a small Markdown note."""
    if purpose == "ask" and json_schema is not None:  # Ask in the desktop app (it may change the search)
        if "search everything" in stdin.rsplit("Question:", 1)[-1].lower():  # the student asks to widen it
            return claude.ClaudeResult("", structured={"answer": "Searching everything.", "change_search": True,
                                                       "search_folders": []})
        return claude.ClaudeResult("", structured={"answer": "From your notes: a **tidy** point [1].",
                                                   "change_search": False})
    if purpose == "feed-label":
        return claude.ClaudeResult("", structured=fake_feed_labels(stdin))
    if purpose == "feed-explore":  # the research-explorer skill
        return claude.ClaudeResult("", structured={"topic": "QEC decoders", "queries": ["surface code decoder"],
                                                   "news": False})
    if purpose == "schedule-finder":
        return claude.ClaudeResult("", structured={"items": [
            {"title": "Problem Set 4", "kind": "assignment", "date": "2026-12-04", "start": "23:59", "end": "",
             "location": "", "detail": "Chapters 3 and 4", "quote": "problem set four is due Friday at midnight",
             "time": "[00:00]"},
            {"title": "Office hours", "kind": "office_hours", "date": "", "start": "", "end": "", "location": "Room 210",
             "detail": "", "quote": "come to office hours if you're stuck", "time": "[00:00]"}]})
    if purpose == "feed-summary":  # says how much text it got
        words = len(stdin.split())
        return claude.ClaudeResult(f"A summary from {words} words.\n\n**Key points**\n- First point\n")
    if purpose == "transcript-guide":
        return claude.ClaudeResult("# Lecture — Study Guide\n\n## Topic\n- **Term**: as said [00:00]\n")
    if json_schema is not None:
        return claude.ClaudeResult("", structured={"title": "Test deck", "cards": [
            {"front": "What is a test?", "back": "A check."}, {"front": "Fake?", "back": "Yes."}]})
    return claude.ClaudeResult("# Organized\n\n- A **tidy** point [1]\n")


FAKE_ARXIV = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2611.01234v2</id>
    <published>2026-11-02T18:00:00Z</published>
    <title>Surface Codes Below
      Threshold on a Superconducting Processor</title>
    <summary>We demonstrate logical error rates that fall as the code distance grows.</summary>
    <author><name>Ada Lovelace</name></author><author><name>Alan Turing</name></author>
    <link href="http://arxiv.org/abs/2611.01234v2" rel="alternate" type="text/html"/>
    <link title="pdf" href="http://arxiv.org/pdf/2611.01234v2" rel="related" type="application/pdf"/>
    <arxiv:doi>10.1234/QEC.2026.1</arxiv:doi>
  </entry>
</feed>"""

FAKE_S2 = {"data": [
    {"title": "Surface codes below threshold on a superconducting processor", "abstract": "",
     "authors": [{"name": "Ada Lovelace"}], "venue": "Nature", "publicationDate": "2026-11-05",
     "url": "https://www.semanticscholar.org/paper/abc", "openAccessPdf": None,
     "externalIds": {"DOI": "10.1234/qec.2026.1", "ArXiv": "2611.01234"}, "citationCount": 12},
    {"title": "Transformer oil aging in power grids", "abstract": "Insulating oil degrades over time.",
     "authors": [{"name": "Grace Hopper"}], "venue": "IEEE Trans. Power", "publicationDate": "2026-08-01",
     "url": "https://www.semanticscholar.org/paper/oil", "openAccessPdf": None,
     "externalIds": {"DOI": "10.5555/oil"}, "citationCount": 1},
]}

FAKE_NEWS = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
  <item><title>Quantum computer corrects its own errors - Nature</title>
    <link>https://news.google.com/rss/articles/abc123</link>
    <pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate>
    <source url="https://www.nature.com">Nature</source></item>
  <item><title>You won't believe this quantum trick - ClickBait Daily</title>
    <link>https://news.google.com/rss/articles/zzz</link>
    <pubDate>Fri, 20 Nov 2026 11:00:00 GMT</pubDate>
    <source url="https://clickbait.example">ClickBait Daily</source></item>
</channel></rss>"""

FAKE_RELATED = {"recommendedPapers": [
    {"title": "Decoding surface codes in real time", "abstract": "A fast decoder for surface codes.",
     "authors": [{"name": "Claude Shannon"}], "venue": "PRX Quantum", "publicationDate": "2026-06-01",
     "url": "https://www.semanticscholar.org/paper/dec", "openAccessPdf": {"url": "https://example.org/dec.pdf"},
     "externalIds": {"DOI": "10.7777/decode"}, "citationCount": 4}]}


def fake_feed_get(url: str, timeout: int = 20, **_) -> bytes:
    """Canned answers from each feed source (no network)."""
    import json as _json
    if "export.arxiv.org" in url:
        return FAKE_ARXIV
    if url.endswith(".pdf") or "arxiv.org/pdf/" in url:  # an open-access PDF with one page of text
        return _fake_pdf("Decoders turn syndrome measurements into corrections. " * 40)
    if "/recommendations/" in url:
        return _json.dumps(FAKE_RELATED).encode()
    if "semanticscholar.org" in url:
        return _json.dumps(FAKE_S2).encode()
    if "news.google.com" in url:
        return FAKE_NEWS
    if "openalex.org" in url:
        return b'{"results": []}'
    raise feed.FeedError("unexpected URL")


def _fake_pdf(text: str) -> bytes:
    """A tiny real PDF with `text` on one page (no extra libraries)."""
    lines = [text[i:i + 90] for i in range(0, len(text), 90)][:40]
    stream = "BT /F1 9 Tf 40 800 Td 11 TL " + " ".join(f"({ln}) '" for ln in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def fake_feed_labels(stdin: str) -> dict:
    """Relevant unless it's about oil; tagged with the first tag."""
    tags = stdin.split("\n", 1)[0].removeprefix("Tags: ").split("; ")
    labels = []
    for m in re.finditer(r"^\[(\d+)\] (?:PAPER|NEWS): (.*)$", stdin, re.M):
        off = "oil" in m.group(2).lower()
        labels.append({"n": int(m.group(1)), "relevant": not off, "tags": [] if off else tags[:1]})
    return {"labels": labels}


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
