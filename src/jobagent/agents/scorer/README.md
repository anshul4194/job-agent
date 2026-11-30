# Scorer agent

Scores a job 0 to 100 against your profile and writes a one-line reason.

Status: built in phase 2. Code: `agent.py`.

## Weights (your profile's `score_weights`)

Role fit 35, skills and domain 25, seniority 15, location 10, company tier 10, freshness 5.

**Rated by Gemini Flash** (`rate`), 0 to 10 each with a fixed rubric (in the prompt), then scaled by the weight:
- Role fit: 10 = a PM role matching a target title, 7 = product role with a different focus, 4 = partly product, 0 = not product.
- Skills and domain: how many key requirements and the domain show up in the resume text.
- Seniority: 10 = fits your experience, 6 = one level off, 2 = clearly too junior or senior.

**Plain rules** (no model, `rule_points`):
- Company tier from the Companies page (`company_tiers` table, else `config/companies.yaml`): tier 1 = 100% of the weight, tier 2 = 70%, tier 3 = 40%, unlisted = 20% (10 / 7 / 4 / 2 points at weight 10).
- Location: remote (when `remote_ok`), a preferred Indian city or a preferred country = 100%. Another Indian city = 30%. Location unknown = 50%. Elsewhere = 0.
- Freshness: posted today = 100%, then minus 20% for every 2 days. Unknown date = 60%.

The score is the sum, so every point can be traced. `score_reason` reads like:

> Payments PM, close match to fintech background. Bengaluru, tier 2. (role 32 skills 20 level 15 place 10 tier 7 fresh 5)

The task result keeps the raw ratings and points.
