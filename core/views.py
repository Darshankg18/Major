import csv
import json
from collections import Counter
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Avg
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.conf import settings
from functools import wraps
from .forms import CandidateForm, JobForm, RegisterForm, ResumeUploadForm, ReviewForm, SettingsForm
from .models import AuditLog, Candidate, Job, MatchResult, Resume, UserProfile
from .services import process_resume, record_failed_resume, score_candidate


def staff_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)
    return wrapped

def register(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid(): user = form.save(); login(request, user); return redirect("dashboard")
    else: form = RegisterForm()
    return render(request, "registration/register.html", {"form": form})

@login_required
def dashboard(request):
    jobs = Job.objects.filter(owner=request.user).annotate(candidate_count=Count("matches"))
    matches = MatchResult.objects.filter(job__owner=request.user)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return render(request, "core/dashboard.html", {
        "jobs": jobs,
        "metrics": {
            "jobs": jobs.count(),
            "resumes": Resume.objects.filter(job__owner=request.user).count(),
            "screened": matches.count(),
            "shortlisted": matches.filter(review_status="shortlisted").count(),
        },
        "avg_score": round(matches.aggregate(value=Avg("total_score"))["value"] or 0, 2),
        "score_summary": {
            "strong": matches.filter(total_score__gte=profile.strong_match_threshold).count(),
            "potential": matches.filter(total_score__gte=profile.potential_match_threshold, total_score__lt=profile.strong_match_threshold).count(),
            "needs_review": matches.filter(total_score__lt=profile.potential_match_threshold).count(),
        },
        "score_distribution": [
            matches.filter(total_score__lt=40).count(),
            matches.filter(total_score__gte=40, total_score__lt=60).count(),
            matches.filter(total_score__gte=60, total_score__lt=80).count(),
            matches.filter(total_score__gte=80).count(),
        ],
    })

@login_required
def jobs(request):
    jobs = Job.objects.filter(owner=request.user).annotate(candidate_count=Count("matches"))
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    if query:
        jobs = jobs.filter(title__icontains=query) | jobs.filter(department__icontains=query)
    if status in dict(Job.STATUS):
        jobs = jobs.filter(status=status)
    jobs = jobs.order_by("-updated_at", "-created_at")
    page = Paginator(jobs, 12).get_page(request.GET.get("page"))
    return render(request, "core/jobs.html", {
        "jobs": page, "page_obj": page, "query": query,
        "status_filter": status, "status_choices": Job.STATUS,
    })

@login_required
def candidates(request):
    matches = MatchResult.objects.filter(
        job__owner=request.user,
    ).select_related("candidate", "job")
    query = request.GET.get("q", "").strip()
    review = request.GET.get("review", "").strip()
    try:
        minimum_score = max(0, min(100, float(request.GET.get("min_score", 0))))
    except ValueError:
        minimum_score = 0
    if query:
        matches = matches.filter(
            candidate__name__icontains=query
        ) | matches.filter(candidate__email__icontains=query) | matches.filter(job__title__icontains=query)
    if review in dict(MatchResult.REVIEW):
        matches = matches.filter(review_status=review)
    matches = matches.filter(total_score__gte=minimum_score).order_by(
        "-total_score", "candidate__name", "candidate_id"
    )
    page = Paginator(matches, 15).get_page(request.GET.get("page"))
    return render(request, "core/candidates.html", {
        "matches": page, "page_obj": page, "query": query,
        "review_filter": review, "minimum_score": minimum_score,
        "review_choices": MatchResult.REVIEW,
    })

@login_required
def settings_page(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    form = SettingsForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("settings")
    return render(request, "core/settings.html", {"form": form, "profile": profile})

@login_required
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Your password has been changed.")
        return redirect("settings")
    return render(request, "core/password_change.html", {"form": form})

@login_required
def job_create(request):
    form = JobForm(request.POST or None)
    if form.is_valid(): job = form.save(commit=False); job.owner = request.user; job.save(); messages.success(request, "Job created."); return redirect("job_detail", job.pk)
    return render(request, "core/job_form.html", {"form": form, "title": "Create job"})

def owned_job(request, pk): return get_object_or_404(Job, pk=pk, owner=request.user)

@login_required
def job_edit(request, pk):
    job = owned_job(request, pk); form = JobForm(request.POST or None, instance=job)
    if form.is_valid(): form.save(); messages.success(request, "Job updated."); return redirect("job_detail", job.pk)
    return render(request, "core/job_form.html", {"form": form, "title": "Edit job"})

@login_required
def job_delete(request, pk):
    job = owned_job(request, pk)
    if request.method == "POST":
        title = job.title
        job.delete()
        messages.success(request, f"Job '{title}' was deleted.")
        return redirect("jobs")
    return render(request, "core/job_delete.html", {"job": job})

@login_required
def job_detail(request, pk):
    job = owned_job(request, pk)
    matches = job.matches.select_related("candidate").all()
    query = request.GET.get("q", "").strip()
    review = request.GET.get("review", "").strip()
    try:
        minimum_score = max(0, min(100, float(request.GET.get("min_score", 0))))
    except ValueError:
        minimum_score = 0
    if query:
        matches = matches.filter(candidate__name__icontains=query) | matches.filter(candidate__email__icontains=query)
    if review in dict(MatchResult.REVIEW):
        matches = matches.filter(review_status=review)
    matches = matches.filter(total_score__gte=minimum_score).order_by("-total_score", "candidate__name", "candidate_id")
    page = Paginator(matches, 10).get_page(request.GET.get("page"))
    return render(request, "core/job_detail.html", {"job": job, "matches": page, "page_obj": page, "upload_form": ResumeUploadForm(), "query": query, "review_filter": review, "minimum_score": minimum_score, "review_choices": MatchResult.REVIEW, "failed_resumes": job.resumes.filter(status="failed").order_by("-uploaded_at")})

@login_required
def job_report(request, pk):
    job = owned_job(request, pk)
    matches = list(job.matches.select_related("candidate").all())
    resumes = list(job.resumes.all())
    matched_skills = Counter(skill for match in matches for skill in (match.matched_skills or []))
    missing_skills = Counter(skill for match in matches for skill in (match.missing_skills or []))
    score_buckets = {
        "0-39": sum(match.total_score < 40 for match in matches),
        "40-59": sum(40 <= match.total_score < 60 for match in matches),
        "60-79": sum(60 <= match.total_score < 80 for match in matches),
        "80-100": sum(match.total_score >= 80 for match in matches),
    }
    return render(request, "core/job_report.html", {
        "job": job, "matches": matches, "resumes": resumes,
        "parsed_resumes": sum(resume.status == "parsed" for resume in resumes),
        "failed_resumes": sum(resume.status == "failed" for resume in resumes),
        "pending_resumes": sum(resume.status == "processing" for resume in resumes),
        "score_buckets": score_buckets,
        "score_distribution": list(score_buckets.values()),
        "top_matched_skills": matched_skills.most_common(8),
        "top_missing_skills": missing_skills.most_common(8),
        "average_score": round(sum(match.total_score for match in matches) / len(matches), 2) if matches else 0,
        "shortlisted": sum(match.review_status == "shortlisted" for match in matches),
    })

@staff_required
def model_evaluation(request):
    metrics_path = settings.BASE_DIR / "ml_engine" / "artifacts" / "metrics.json"
    metrics = None
    if metrics_path.exists():
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            metrics = None
    return render(request, "core/model_evaluation.html", {"metrics": metrics})

@staff_required
def fairness_audit(request):
    return render(request, "core/fairness_audit.html", {
        "group_data_available": False,
        "minimum_sample_size": 30,
        "safeguards": [
            "Protected characteristics are not extracted from resumes.",
            "Names, photographs, addresses, institutions, and contact details are excluded from ranking.",
            "No selection-rate comparison is calculated without lawful, consented group data.",
            "Scores support human review and do not automatically reject candidates.",
        ],
    })

@staff_required
def audit_log(request):
    logs = AuditLog.objects.filter(owner=request.user).order_by("-created_at")
    page = Paginator(logs, 20).get_page(request.GET.get("page"))
    return render(request, "core/audit_log.html", {"logs": page, "page_obj": page})

@login_required
def upload_resumes(request, pk):
    job = owned_job(request, pk)
    form = ResumeUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "Upload rejected: " + " ".join(form.errors.get("files", [])))
        return redirect("job_detail", job.pk)
    for upload in form.cleaned_data["files"]:
        try: process_resume(job, upload); messages.success(request, f"{upload.name} processed.")
        except (ValueError, OSError) as exc:
            try:
                record_failed_resume(job, upload, exc)
            except ValueError:
                pass
            messages.error(request, f"{upload.name}: {exc}")
    return redirect("job_detail", job.pk)

@login_required
def review_match(request, pk):
    match = get_object_or_404(MatchResult.objects.select_related("job"), pk=pk, job__owner=request.user)
    form = ReviewForm(request.POST or None, instance=match)
    if request.method == "POST" and form.is_valid():
        form.save()
        AuditLog.objects.create(owner=request.user, action="reviewed", object_type="match", object_id=match.pk, metadata={"status": match.review_status, "has_notes": bool(match.review_notes)})
    return redirect("job_detail", match.job.pk)

@login_required
def candidate_detail(request, pk):
    candidate = get_object_or_404(Candidate, pk=pk, owner=request.user)
    match = get_object_or_404(
        MatchResult.objects.select_related("job"),
        candidate=candidate,
        job__owner=request.user,
    )
    form = CandidateForm(request.POST or None, instance=candidate)
    if request.method == "POST" and form.is_valid():
        form.save()
        payload = score_candidate(match.job, candidate)
        MatchResult.objects.filter(pk=match.pk).update(**payload)
        AuditLog.objects.create(
            owner=request.user, action="updated_candidate",
            object_type="candidate", object_id=candidate.pk,
        )
        messages.success(request, "Candidate information and match score updated.")
        return redirect("candidate_detail", match.pk)
    ml_score = None
    model_path = settings.BASE_DIR / "ml_engine" / "artifacts" / "resume_ranker.joblib"
    if model_path.exists():
        try:
            from ml_engine.trainer import predict_score
            ml_score = predict_score(model_path, candidate.extracted_text, match.job.description)
        except (OSError, ValueError, EOFError, ImportError):
            ml_score = None
    return render(request, "core/candidate_detail.html", {
        "candidate": candidate, "match": match, "form": form,
        "resume": candidate.resumes.filter(job=match.job).first(),
        "ml_score": ml_score,
        "review_form": ReviewForm(instance=match),
    })

@login_required
def candidate_history(request, pk):
    candidate = get_object_or_404(Candidate, pk=pk, owner=request.user)
    matches = candidate.matches.filter(job__owner=request.user).select_related("job").order_by("-updated_at", "-total_score")
    return render(request, "core/candidate_history.html", {"candidate": candidate, "matches": matches})

@login_required
def export_csv(request, pk):
    job = owned_job(request, pk)
    matches = job.matches.select_related("candidate").all()
    query = request.GET.get("q", "").strip()
    review = request.GET.get("review", "").strip()
    try:
        minimum_score = max(0, min(100, float(request.GET.get("min_score", 0))))
    except ValueError:
        minimum_score = 0
    if query:
        matches = matches.filter(candidate__name__icontains=query) | matches.filter(candidate__email__icontains=query)
    if review in dict(MatchResult.REVIEW):
        matches = matches.filter(review_status=review)
    matches = matches.filter(total_score__gte=minimum_score).order_by("-total_score", "candidate__name", "candidate_id")
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{job.title.replace(" ", "_")}_candidates.csv"'
    writer = csv.writer(response); writer.writerow(["Rank", "Candidate", "Email", "Score", "Matched skills", "Missing skills", "Review status"])
    for rank, match in enumerate(matches, 1):
        writer.writerow([rank, match.candidate.name, match.candidate.email, match.total_score, ", ".join(match.matched_skills), ", ".join(match.missing_skills), match.review_status])
    return response

@login_required
def resume_file(request, pk):
    resume = get_object_or_404(Resume.objects.select_related("job"), pk=pk)
    if resume.job.owner_id != request.user.id: raise PermissionDenied
    if not resume.file: raise Http404
    return FileResponse(resume.file.open("rb"), as_attachment=False, filename=resume.file.name.rsplit("/", 1)[-1])
