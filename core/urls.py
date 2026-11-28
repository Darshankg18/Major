from django.contrib.auth import views as auth_views
from django.urls import path
from . import views
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("register/", views.register, name="register"),
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("jobs/", views.jobs, name="jobs"), path("jobs/new/", views.job_create, name="job_create"),
    path("candidates/", views.candidates, name="candidates"),
    path("settings/", views.settings_page, name="settings"),
    path("settings/password/", views.password_change, name="password_change"),
    path("jobs/<int:pk>/", views.job_detail, name="job_detail"),
    path("jobs/<int:pk>/edit/", views.job_edit, name="job_edit"),
    path("jobs/<int:pk>/delete/", views.job_delete, name="job_delete"),
    path("jobs/<int:pk>/upload/", views.upload_resumes, name="upload_resumes"),
    path("jobs/<int:pk>/export.csv", views.export_csv, name="export_csv"),
    path("jobs/<int:pk>/report/", views.job_report, name="job_report"),
    path("model-evaluation/", views.model_evaluation, name="model_evaluation"),
    path("fairness-audit/", views.fairness_audit, name="fairness_audit"),
    path("audit-log/", views.audit_log, name="audit_log"),
    path("matches/<int:pk>/review/", views.review_match, name="review_match"),
    path("matches/<int:pk>/candidate/", views.candidate_detail, name="candidate_detail"),
    path("candidates/profile/<int:pk>/", views.candidate_history, name="candidate_history"),
    path("resumes/<int:pk>/file/", views.resume_file, name="resume_file"),
]
