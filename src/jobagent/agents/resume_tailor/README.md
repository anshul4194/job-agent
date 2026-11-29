# Resume tailor agent

Renders your master resume (phase 1) and, from phase 3, a tailored copy for one job.

Status: built. Code: `agent.py`.

## Phase 1 (built): `render_resume` task

Renders the master resume from your profile with `jobagent.documents.resume_pdf`, checks it is 2 pages, and uploads it to Storage at `resumes/master/<prefix>_Master.pdf`.

## Phase 3 (planned): `tailor` task

1. Claude Sonnet gets the JD, the master resume as YAML, and strict rules: rewrite at most 6 bullets and the summary, reorder skills, never invent numbers, employers, titles or dates, keep every bullet to its current length (plus or minus 15%).
2. The edited YAML is validated against the `Resume` model and a diff check rejects any new number that isn't in the master.
3. Rendered with the same layout, checked to stay 2 pages, named with `documents.naming.document_name` (Anshul_Kandari_PM_{Company}.pdf, then _2), uploaded, and the job moves to "Resume ready".
