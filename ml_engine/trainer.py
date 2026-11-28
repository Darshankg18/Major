import json
import csv
import zipfile
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

REQUIRED_COLUMNS = {"resume_text", "job_description", "label"}


def _read_rows(dataset_path):
    if dataset_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(dataset_path) as archive:
            csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if not csv_names:
                raise ValueError("ZIP dataset does not contain a CSV file.")
            with archive.open(csv_names[0]) as handle:
                return list(csv.DictReader((line.decode("utf-8-sig", errors="replace") for line in handle)))
    with dataset_path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _normalize_rows(rows):
    columns = set(rows[0]) if rows else set()
    if REQUIRED_COLUMNS.issubset(columns):
        return [
            (row["resume_text"], row["job_description"], int(row["label"]))
            for row in rows
            if row.get("resume_text", "").strip() and row.get("job_description", "").strip()
            and row.get("label", "").strip() in {"0", "1"}
        ], False
    score_column = "matched_score"
    if score_column not in columns:
        raise ValueError("Dataset must contain resume_text/job_description/label or matched_score resume fields.")
    position_column = next((column for column in columns if column.lstrip("\ufeff") == "job_position_name"), "")
    normalized = []
    for row in rows:
        try:
            score = float(row.get(score_column, ""))
        except ValueError:
            continue
        resume_text = " ".join(row.get(column, "") for column in (
            "career_objective", "skills", "degree_names", "major_field_of_studies",
            "professional_company_names", "positions", "responsibilities",
            "certification_skills", "languages",
        ) if row.get(column, "").strip())
        job_text = " ".join(row.get(column, "") for column in (
            position_column, "educationaL_requirements", "experiencere_requirement",
            "skills_required", "related_skils_in_job", "responsibilities.1",
        ) if row.get(column, "").strip())
        if resume_text.strip() and job_text.strip():
            normalized.append((resume_text, job_text, int(score >= 0.50)))
    return normalized, True


def train_classifier(dataset_path, output_dir, random_state=42):
    dataset_path = Path(dataset_path)
    output_dir = Path(output_dir)
    if not dataset_path.exists():
        raise ValueError(f"Dataset not found: {dataset_path}")
    rows = _read_rows(dataset_path)
    valid_rows, derived_labels = _normalize_rows(rows)
    if len(valid_rows) < 12 or {row[2] for row in valid_rows} != {0, 1}:
        raise ValueError("At least 12 rows and both labels (0 and 1) are required.")
    texts = [f"{resume} [JOB] {job}" for resume, job, _ in valid_rows]
    labels = [label for _, _, label in valid_rows]
    train_x, test_x, train_y, test_y = train_test_split(
        texts, labels, test_size=0.25, random_state=random_state, stratify=labels,
    )
    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=1, max_features=10000)),
        ("classifier", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=random_state)),
    ])
    pipeline.fit(train_x, train_y)
    predictions = pipeline.predict(test_x)
    probabilities = pipeline.predict_proba(test_x)[:, 1]
    metrics = {
        "model": "tfidf-logistic-regression",
        "dataset": str(dataset_path),
        "dataset_type": "synthetic" if "synthetic" in dataset_path.name.lower() else "attached",
        "rows": int(len(valid_rows)),
        "train_rows": int(len(train_x)),
        "test_rows": int(len(test_x)),
        "accuracy": round(float(accuracy_score(test_y, predictions)), 4),
        "precision": round(float(precision_score(test_y, predictions, zero_division=0)), 4),
        "recall": round(float(recall_score(test_y, predictions, zero_division=0)), 4),
        "f1": round(float(f1_score(test_y, predictions, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(test_y, probabilities)), 4),
        "random_state": random_state,
        "warning": (
            "Labels were derived from matched_score >= 0.50; validate this target before employment use."
            if derived_labels else
            "Validate labels for representativeness, consent, and bias before employment use."
        ),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, output_dir / "resume_ranker.joblib")
    (output_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def predict_score(model_path, resume_text, job_description):
    pipeline = joblib.load(model_path)
    text = f"{resume_text} [JOB] {job_description}"
    return round(float(pipeline.predict_proba([text])[0][1] * 100), 2)
