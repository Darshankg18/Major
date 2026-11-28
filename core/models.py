import hashlib
from django.conf import settings
from django.core.validators import FileExtensionValidator, MinValueValidator, MaxValueValidator
from django.db import models

class Job(models.Model):
    STATUS = [("draft", "Draft"), ("open", "Open"), ("closed", "Closed")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="jobs")
    title = models.CharField(max_length=160)
    department = models.CharField(max_length=120, blank=True)
    description = models.TextField()
    required_skills = models.JSONField(default=list, blank=True)
    preferred_skills = models.JSONField(default=list, blank=True)
    min_experience = models.PositiveIntegerField(default=0)
    preferred_experience = models.PositiveIntegerField(default=0)
    education = models.CharField(max_length=160, blank=True)
    certifications = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="draft")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self): return self.title

class Candidate(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="candidates")
    name = models.CharField(max_length=160, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    education = models.TextField(blank=True)
    skills = models.JSONField(default=list, blank=True)
    experience_years = models.PositiveIntegerField(default=0)
    certifications = models.TextField(blank=True)
    extracted_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class Resume(models.Model):
    STATUS = [("processing", "Processing"), ("parsed", "Parsed"), ("failed", "Failed")]
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="resumes")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="resumes")
    file = models.FileField(upload_to="resumes/%Y/%m/")
    file_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=12, choices=STATUS, default="processing")
    error_message = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "file_hash"], name="unique_job_resume")]

class MatchResult(models.Model):
    REVIEW = [("under_review", "Under review"), ("shortlisted", "Shortlisted"), ("not_shortlisted", "Not shortlisted")]
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="matches")
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="matches")
    total_score = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(100)])
    components = models.JSONField(default=dict)
    matched_skills = models.JSONField(default=list)
    missing_skills = models.JSONField(default=list)
    evidence = models.JSONField(default=list)
    review_status = models.CharField(max_length=20, choices=REVIEW, default="under_review")
    review_notes = models.TextField(blank=True)
    scoring_version = models.CharField(max_length=30, default="heuristic-v1")
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "candidate"], name="unique_job_candidate_match")]
        ordering = ["-total_score", "candidate__name", "candidate_id"]

class AuditLog(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=80)
    object_id = models.PositiveIntegerField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class UserProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    strong_match_threshold = models.PositiveIntegerField(default=80, validators=[MinValueValidator(0), MaxValueValidator(100)])
    potential_match_threshold = models.PositiveIntegerField(default=60, validators=[MinValueValidator(0), MaxValueValidator(100)])
    theme = models.CharField(max_length=10, choices=[("light", "Light"), ("dark", "Dark")], default="light")

    def __str__(self):
        return f"{self.user.username} settings"
