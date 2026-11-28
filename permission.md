# SmartHire AI Permissions

SmartHire is a recruiter-facing application. All job, resume, candidate, screening,
report, and audit data is scoped to the authenticated user who created it.

- Anonymous visitors may only use registration and login.
- Authenticated recruiters may create and edit their own jobs, upload resumes,
  review candidates, export their own results, and view their own reports.
- Uploaded resumes are served only through an authenticated, ownership-checked
  view; media files must not be exposed as a public directory in production.
- The ranking engine intentionally excludes protected characteristics and does
  not infer them from names, photographs, addresses, or institutions.
- Shortlisting is a human review action. A score is not an automated hiring
  decision.

Deployment operators should also restrict filesystem access to `media/`, rotate
`DJANGO_SECRET_KEY`, and set `DJANGO_DEBUG=False`.
