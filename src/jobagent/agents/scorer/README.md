# Scorer agent

Scores a job 0 to 100 against your profile and writes a one-line reason.

Status: planned for phase 2. Code: `agent.py`.

## Weights (editable in your profile, `score_weights`)

Role fit 35, skills and domain 25, seniority 15, location 10, company tier 10, freshness 5.

- Company tier comes from `config/companies.yaml` (the `company_tiers` table): tier 1 = 10 points, tier 2 = 7, tier 3 = 4, unlisted = 2.
- Freshness: posted today = 5, then minus 1 point for every 2 days.
- Location uses your preferred cities, abroad countries and remote flag.
- Gemini Flash rates role fit, skills and seniority with a fixed rubric and must return JSON. The score is the sum, so you can see where each point came from.
