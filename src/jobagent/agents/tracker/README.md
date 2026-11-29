# Tracker agent

Reads recruiter replies in Gmail and moves job statuses forward.

Status: planned for phase 4. Code: `agent.py`.

## Plan

- Runs after every scan. Looks at new emails from companies in your jobs table.
- Gemini Flash classifies each one: interview invite or HR call, rejection, assessment, offer, or other.
- Moves the matching job's status (for example to "HR call") and logs an `info` event with the email subject. Anything unclear is logged for you to check instead of guessed.
