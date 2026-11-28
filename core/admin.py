from django.contrib import admin
from .models import AuditLog, Candidate, Job, MatchResult, Resume
admin.site.register([Job, Candidate, Resume, MatchResult, AuditLog])
