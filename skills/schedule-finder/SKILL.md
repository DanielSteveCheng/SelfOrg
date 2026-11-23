---
name: schedule-finder
description: Find everything a student could put on a calendar or to-do list in a lecture transcript or class notes (assignments, due dates, quizzes, exams, readings, office hours, class changes) and list each one with its date and time when one is said. Use when the user asks what's due, what to schedule, or to pull deadlines out of a recording, transcript or notes, including notes in their SelfOrg vault.
---

# Schedule finder

Read a lecture transcript (or class notes) and list every schedulable item in it, so the
student can add each one to a to-do list or calendar. The SelfOrg app uses these same files
when you press **Notes with Claude** on a recording, so results match.

## Steps

1. **Read the source**: a transcript (lines start with `[mm:ss]` timestamps), a note, or pasted
   text. Find out the date of the lecture: the user may say it, a SelfOrg recording's audio name
   ends in `YYYYMMDD-HHMMSS`, or ask. Relative dates ("next Friday") are counted from it.
2. **Find the items** following every rule in [rules.md](rules.md).
3. **Output** JSON in the shape of [found.schema.json](found.schema.json), or, when the user is
   reading the answer, a short list: `Found "<title>" — <date> <time> (<kind>) [mm:ss]`, with
   "no date given" when none was said.
4. **Offer to add them.** In a SelfOrg vault (a folder with `_tasks/` and `_calendar/`), only add
   items the user confirms:
   - a task in today's list `_tasks/<today>.md`: `- [ ] <title> due:<YYYY-MM-DD>`;
   - an event in `_calendar/<YYYY-MM>.md`: `- <YYYY-MM-DD> | <HH:MM-HH:MM> | <title> | <location>`
     (leave the time out for an all-day event).
