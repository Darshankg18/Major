from functools import lru_cache
import hashlib
import logging
import re
from pathlib import Path
from django.conf import settings
from .models import Candidate, MatchResult, Resume

logger = logging.getLogger(__name__)

SKILLS = {
    "python", "django", "java", "javascript", "typescript", "react", "sql",
    "postgresql", "mysql", "machine learning", "scikit-learn", "tensorflow",
    "pandas", "numpy", "docker", "aws", "git", "html", "css", "nlp",
    "rest api", "excel", "communication", "project management",
}

_DEGREE_LEVELS = [
    (4, re.compile(r"(?<![a-z0-9])(?:ph\.?d|doctorate|doctor of philosophy)(?![a-z0-9])", re.I)),
    (3, re.compile(r"(?<![a-z0-9])(?:master(?:'s)?|masters|master of|m\.?sc|m\.?tech|mtech|mba|mca|m\.?s|m\.?e|m\.?a)(?![a-z0-9])", re.I)),
    (2, re.compile(r"(?<![a-z0-9])(?:bachelor(?:'s)?|bachelors|bachelor of|b\.?sc|bsc|b\.?tech|btech|b\.?e|bca|b\.?eng|b\.?s|b\.?a|undergraduate)(?![a-z0-9])", re.I)),
    (1, re.compile(r"(?<![a-z0-9])(?:associate(?:'s)?(?:\s+degree)?|diploma)(?![a-z0-9])", re.I)),
]

_EDUCATION_HEADER = re.compile(r"^(?:education|academic background|qualifications)\b[:\s]*$", re.I)
_SECTION_HEADER = re.compile(
    r"^(?:experience|work experience|work history|employment|skills|technical skills|projects|certifications|summary|profile|objective|publications|awards)\b[:\s]*$",
    re.I,
)


def _extract_skills(lower_text):
    return sorted(
        skill for skill in SKILLS
        if re.search(rf"(?<![a-z0-9]){re.escape(skill)}(?![a-z0-9])", lower_text)
    )


def _extract_education(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    collected = []
    seen = set()
    in_edu_section = False
    section_lines = 0

    for line in lines:
        if _EDUCATION_HEADER.match(line):
            in_edu_section = True
            section_lines = 0
            continue
        if in_edu_section:
            if _SECTION_HEADER.match(line) or section_lines >= 4:
                in_edu_section = False
            else:
                key = line.lower()
                if key not in seen:
                    seen.add(key)
                    collected.append(line)
                section_lines += 1
                continue

        if any(pattern.search(line) for _, pattern in _DEGREE_LEVELS):
            key = line.lower()
            if key not in seen:
                seen.add(key)
                collected.append(line)

    return "; ".join(collected)[:500]


def _education_level(text):
    for level, pattern in _DEGREE_LEVELS:
        if pattern.search(text or ""):
            return level
    return 0


def _score_education(job_education, candidate_education):
    if not (job_education or "").strip():
        return 100
    if not (candidate_education or "").strip():
        return 0
    if job_education.strip().lower() in candidate_education.lower():
        return 100
    job_level = _education_level(job_education)
    cand_level = _education_level(candidate_education)
    if job_level > 0 and cand_level >= job_level:
        return 100
    return 0


@lru_cache(maxsize=1)
def _get_sbert_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer("all-MiniLM-L6-v2")


def _semantic_similarity(job_description, candidate_text):
    job_desc = (job_description or "").strip()
    cand_text = (candidate_text or "").strip()
    if not job_desc or not cand_text:
        return 0.0

    try:
        model = _get_sbert_model()
        embeddings = model.encode([job_desc, cand_text], normalize_embeddings=True)
        similarity = float(embeddings[0] @ embeddings[1])
        return round(max(0.0, min(1.0, similarity)) * 100, 2)
    except Exception as exc:
        logger.warning("SBERT semantic scoring unavailable (%s); falling back to TF-IDF cosine.", exc)
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity

        matrix = TfidfVectorizer(stop_words="english").fit_transform([job_desc, cand_text])
        similarity = float(cosine_similarity(matrix[0:1], matrix[1:2])[0][0])
        return round(max(0.0, min(1.0, similarity)) * 100, 2)


def extract_text(upload):
    suffix = Path(upload.name).suffix.lower()
    data = upload.read()
    upload.seek(0)
    if suffix == ".pdf":
        try:
            import fitz
            return "\n".join(page.get_text() for page in fitz.open(stream=data, filetype="pdf"))
        except Exception as exc:
            raise ValueError(f"PDF could not be parsed: {exc}") from exc
    if suffix == ".docx":
        try:
            from docx import Document
            import io
            return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
        except Exception as exc:
            raise ValueError(f"DOCX could not be parsed: {exc}") from exc
    raise ValueError("Only PDF and DOCX resumes are supported.")


def parse_resume(text):
    normalized = re.sub(r"\s+", " ", text).strip()
    email = (re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", normalized) or [""])[0]
    phone = (re.search(r"(?:\+?\d[\d\s().-]{7,}\d)", normalized) or [""])[0]
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    name = lines[0][:160] if lines and "@" not in lines[0] else ""
    lower = normalized.lower()
    skills = _extract_skills(lower)
    years = [int(x) for x in re.findall(r"(\d+)\+?\s+years?", lower)]
    education = _extract_education(text)
    return {
        "name": name,
        "email": email,
        "phone": phone,
        "skills": skills,
        "experience_years": max(years, default=0),
        "education": education,
        "certifications": "",
        "extracted_text": normalized,
    }


def score_candidate(job, candidate):
    required = set(job.required_skills or [])
    preferred = set(job.preferred_skills or [])
    skills = set(candidate.skills or [])
    matched, missing = sorted(required & skills), sorted(required - skills)
    required_score = 100 if not required else len(matched) / len(required) * 100
    preferred_score = 100 if not preferred else len(preferred & skills) / len(preferred) * 100
    exp_score = min(100, candidate.experience_years / max(job.min_experience, 1) * 100) if job.min_experience else 100
    semantic = _semantic_similarity(job.description, candidate.extracted_text)
    education = _score_education(job.education, candidate.education)
    total = round(required_score * .35 + semantic * .25 + exp_score * .20 + preferred_score * .10 + education * .10, 2)
    evidence = [f"Resume contains {skill}." for skill in matched]
    return {
        "total_score": min(100, max(0, total)),
        "components": {
            "required": round(required_score, 2),
            "semantic": round(semantic, 2),
            "experience": round(exp_score, 2),
            "preferred": round(preferred_score, 2),
            "education": education,
        },
        "matched_skills": matched,
        "missing_skills": missing,
        "evidence": evidence,
    }


def process_resume(job, upload):
    data = upload.read()
    upload.seek(0)
    if len(data) > settings.MAX_UPLOAD_SIZE: raise ValueError(f"File exceeds {settings.MAX_UPLOAD_SIZE // 1048576} MB limit.")
    digest = hashlib.sha256(data).hexdigest()
    if Resume.objects.filter(job=job, file_hash=digest).exists(): raise ValueError("This resume is already uploaded for this job.")
    parsed = parse_resume(extract_text(upload))
    candidate = Candidate.objects.create(owner=job.owner, **parsed)
    resume = Resume.objects.create(job=job, candidate=candidate, file=upload, file_hash=digest, status="parsed")
    payload = score_candidate(job, candidate)
    MatchResult.objects.update_or_create(job=job, candidate=candidate, defaults=payload)
    return resume


def record_failed_resume(job, upload, error_message):
    data = upload.read()
    upload.seek(0)
    digest = hashlib.sha256(data).hexdigest()
    if Resume.objects.filter(job=job, file_hash=digest).exists():
        raise ValueError("This resume is already uploaded for this job.")
    return Resume.objects.create(
        job=job,
        candidate=Candidate.objects.create(owner=job.owner),
        file=upload,
        file_hash=digest,
        status="failed",
        error_message=str(error_message),
    )
