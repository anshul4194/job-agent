# Applicator agent

Fills an application form for a job you chose, stops whenever unsure, and submits only after you approve.

Status: planned for phase 4. Code: `agent.py`.

## Flow

1. `apply` task: open the apply link (cleared by the Safety guard) in the Playwright browser.
2. If the site needs an account: create one with your email and a generated password, then save the login to Bitwarden (`bw` CLI) before continuing. Verification emails and OTPs are read from Gmail.
3. Fill each field from the profile and answer bank. Claude reads the form and maps fields to answer keys. A field with no confident match, a CAPTCHA, or a login page raises `NeedsUser`: the task stops, a `stuck` event is logged with a screenshot, and you get a Telegram alert.
4. When every field is filled: screenshots plus a list of every field and value go to the dashboard, and the job moves to "Ready to submit".
5. `submit` task (only created by your Approve button): re-checks the page is unchanged, clicks Submit, saves a confirmation screenshot, and moves the job to "Applied".

Hard rule: this agent never clicks a final submit button inside an `apply` task. A test enforces it.
