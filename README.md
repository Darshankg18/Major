# SmartHire AI

SmartHire is a Django-based resume screening workspace for human-reviewed,
evidence-based candidate ranking. It parses PDF and DOCX resumes, stores
job-scoped candidates, calculates a transparent weighted match score, records
review actions, and exports rankings to CSV.

## Quick start

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
py manage.py makemigrations
py manage.py migrate
py manage.py createsuperuser
py manage.py runserver
```

Open `http://127.0.0.1:8000/`, register or sign in, create a job, and upload
PDF/DOCX resumes. Run tests with `py manage.py test`.

## Architecture and scoring

`core/services.py` isolates parsing, extraction, and scoring from views. The
default transparent heuristic is: required skills 35%, text evidence similarity
25%, experience 20%, preferred skills 10%, and education 10%. Scores are
bounded to 0-100 and include matched/missing evidence. This is not a calibrated
probability or an automated hiring decision.

SQLite is used locally. Set `DATABASES` to MySQL in `config/settings.py` (and
install a compatible driver) for deployment. Optional NLP/ML packages are
listed for future evaluation workflows; the core parser remains usable without
an API key or downloaded model.

## Train the included model

The repository includes `ml_engine/data/synthetic_resumes.csv`, a small,
clearly labeled development dataset. It is not real hiring data and its metrics
must not be used to make employment decisions. Train a reproducible baseline:

```powershell
py manage.py train_model
```

This creates `ml_engine/artifacts/resume_ranker.joblib` and
`ml_engine/artifacts/metrics.json` (ignored by Git). The model is a TF-IDF
vectorizer plus Logistic Regression trained on resume text and the target job
description. You can train on your own consented, anonymized CSV:

```powershell
py manage.py train_model --dataset C:\data\labeled_resumes.csv
```

The CSV must contain `resume_text`, `job_description`, and binary `label`
columns, with at least 12 rows and both labels. The model is kept separate from
the default transparent matcher until it has been evaluated on representative
data. Do not treat recruiter history as unbiased ground truth.

The trainer also accepts a ZIP containing a resume dataset with the attached
dataset schema (`matched_score`, resume profile fields, and job requirement
fields). It builds resume/job text from job-relevant fields and derives a
temporary binary label using `matched_score >= 0.50`; this threshold is a
development choice and must be validated before production use:

```powershell
py manage.py train_model --dataset C:\data\archive.zip
```

## Production notes

Set `DJANGO_DEBUG=False`, a strong `DJANGO_SECRET_KEY`, explicit
`DJANGO_ALLOWED_HOSTS`, run `collectstatic`, and serve media through an
authenticated endpoint or private object storage. Gunicorn entrypoint:
`gunicorn config.wsgi:application`.

Protected characteristics are excluded from ranking and never inferred.
Fairness analysis requires lawfully collected, sufficiently sized group data;
the absence of such data must be reported as unavailable rather than fabricated.

## License

This project is licensed under the [MIT License](LICENSE).
