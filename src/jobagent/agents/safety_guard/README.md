# Safety guard agent

Checks every link and attachment before any agent opens it. Suspicious ones are skipped and logged.

Status: planned for phase 2. Code: `agent.py`.

## Checks

1. Google Safe Browsing lookup (free API key) for every URL.
2. Rules: URL shorteners are expanded first; IP-address hosts, look-alike domains (for example `linkedln.com`), non-HTTPS apply pages, and file downloads other than PDF or DOCX are blocked.
3. Known-good list: linkedin.com, naukri.com, iimjobs.com, protocoljobs.ai, greenhouse.io, lever.co, myworkdayjobs.com, ashbyhq.com, smartrecruiters.com and company domains.

Each block writes a `security` event (URL, reason, where it was found). It is a library the Scout and Applicator call, not a queue consumer, so `handles` is empty.
