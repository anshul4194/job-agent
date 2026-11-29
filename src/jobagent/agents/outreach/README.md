# Outreach agent

Drafts emails and LinkedIn messages, and finds referral contacts. Never sends anything.

Status: planned for phase 3. Code: `agent.py`.

## `outreach` task (jobs from posts that say "email me" or "DM me")

- Email: a Gmail draft (compose scope, never send) to the address in the post, greeting the person by name, a short human subject and body, with the tailored resume attached.
- DM: stores the poster and their profile link, and writes a short, casual DM. It tries to leave the text typed in LinkedIn's message box so you only press Send. If LinkedIn doesn't keep it, the dashboard shows a copy button and the profile link.

## `find_referrals` task

5 to 10 people at the job's company, ranked: 1st-degree connections, alumni (NMIMS, Army Institute of Technology Pune), senior PMs, HR or recruiters, then 2nd-degree. Saves name, title, degree, profile link and why they were picked, plus one shared note you can send with a connection request or as a referral ask.
