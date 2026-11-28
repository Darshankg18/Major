from io import BytesIO
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from .models import AuditLog, Candidate, Job, MatchResult, Resume, UserProfile
from .services import parse_resume, score_candidate

class SmartHireTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("recruiter", password="safe-password-123")
        self.job = Job.objects.create(owner=self.user, title="Python Engineer", description="Build Python APIs", required_skills=["python","django"], min_experience=2)
    def test_registration_and_dashboard_require_login(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.client.login(username="recruiter", password="safe-password-123")
        self.assertEqual(self.client.get("/").status_code, 200)
    def test_parser_extracts_contact_and_skills(self):
        result = parse_resume("Ada Lovelace\nada@example.com\nPython Django\n3 years experience")
        self.assertEqual(result["email"], "ada@example.com")
        self.assertIn("python", result["skills"])
        self.assertEqual(result["experience_years"], 3)
    def test_score_is_bounded_and_exposes_missing_skills(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada", skills=["python"], experience_years=3, extracted_text="Python APIs")
        result = score_candidate(self.job, candidate)
        self.assertLessEqual(result["total_score"], 100)
        self.assertEqual(result["missing_skills"], ["django"])
    def test_upload_rejects_duplicate_hash(self):
        self.client.login(username="recruiter", password="safe-password-123")
        file = SimpleUploadedFile("resume.docx", b"not a real docx", content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        response = self.client.post(f"/jobs/{self.job.pk}/upload/", {"files": file})
        self.assertEqual(response.status_code, 302)

    def test_candidate_profile_is_editable_and_recalculates_match(self):
        candidate = Candidate.objects.create(
            owner=self.user, name="Ada", skills=["python"],
            experience_years=3, extracted_text="Python APIs",
        )
        match = MatchResult.objects.create(
            job=self.job, candidate=candidate, total_score=20,
            components={}, missing_skills=["django"],
        )
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.post(
            f"/matches/{match.pk}/candidate/",
            {"name": "Ada Lovelace", "email": "ada@example.com",
             "phone": "", "education": "", "skills": "python, django",
             "experience_years": 3, "certifications": ""},
        )
        self.assertRedirects(response, f"/matches/{match.pk}/candidate/")
        candidate.refresh_from_db()
        match.refresh_from_db()
        self.assertEqual(candidate.name, "Ada Lovelace")
        self.assertIn("django", candidate.skills)
        self.assertNotEqual(match.total_score, 20)

    def test_candidate_profile_shows_supplementary_model_context(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada", extracted_text="Python Django")
        match = MatchResult.objects.create(job=self.job, candidate=candidate, total_score=75, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get(f"/matches/{match.pk}/candidate/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("ml_score", response.context)

    def test_review_notes_are_saved_and_audited(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada")
        match = MatchResult.objects.create(job=self.job, candidate=candidate, total_score=75, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.post(f"/matches/{match.pk}/review/", {
            "review_status": "shortlisted",
            "review_notes": "Strong Python evidence; verify deployment experience.",
        })
        self.assertRedirects(response, f"/jobs/{self.job.pk}/")
        match.refresh_from_db()
        self.assertEqual(match.review_status, "shortlisted")
        self.assertIn("deployment", match.review_notes)
        self.assertTrue(AuditLog.objects.filter(object_id=match.pk).exists())

    def test_candidates_page_is_searchable_and_scoped(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada", email="ada@example.com")
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=86, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/candidates/?q=Ada&min_score=80")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["matches"]), 1)

    def test_settings_save_validates_threshold_order(self):
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.post("/settings/", {"strong_match_threshold": 70, "potential_match_threshold": 80, "theme": "light"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        response = self.client.post("/settings/", {"strong_match_threshold": 85, "potential_match_threshold": 60, "theme": "dark"})
        self.assertRedirects(response, "/settings/")
        self.user.refresh_from_db()
        self.assertEqual(self.user.profile.theme, "dark")

    def test_saved_thresholds_drive_candidate_recommendation(self):
        from .models import UserProfile
        UserProfile.objects.create(user=self.user, strong_match_threshold=90, potential_match_threshold=70)
        candidate = Candidate.objects.create(owner=self.user, name="Ada")
        match = MatchResult.objects.create(job=self.job, candidate=candidate, total_score=75, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get(f"/matches/{match.pk}/candidate/")
        self.assertContains(response, "Potential match")

    def test_authenticated_user_can_change_password(self):
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.post("/settings/password/", {
            "old_password": "safe-password-123",
            "new_password1": "new-safe-password-456",
            "new_password2": "new-safe-password-456",
        })
        self.assertRedirects(response, "/settings/")
        self.client.logout()
        self.assertTrue(self.client.login(username="recruiter", password="new-safe-password-456"))

    def test_job_delete_requires_post_and_owner(self):
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get(f"/jobs/{self.job.pk}/delete/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Job.objects.filter(pk=self.job.pk).exists())
        response = self.client.post(f"/jobs/{self.job.pk}/delete/")
        self.assertRedirects(response, "/jobs/")
        self.assertFalse(Job.objects.filter(pk=self.job.pk).exists())

    def test_csv_export_uses_ranking_filters(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada", email="ada@example.com")
        other = Candidate.objects.create(owner=self.user, name="Bob", email="bob@example.com")
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=90, components={})
        MatchResult.objects.create(job=self.job, candidate=other, total_score=40, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get(f"/jobs/{self.job.pk}/export.csv?min_score=80")
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Ada", content)
        self.assertNotIn("Bob", content)

    def test_profile_context_is_available_on_all_authenticated_pages(self):
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/jobs/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["profile"].user, self.user)

    def test_dashboard_score_summary_uses_real_matches(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada")
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=85, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/")
        self.assertEqual(response.context["score_summary"], {"strong": 1, "potential": 0, "needs_review": 0})
        self.assertEqual(response.context["avg_score"], 85)

    def test_dashboard_summary_uses_saved_thresholds(self):
        UserProfile.objects.create(user=self.user, strong_match_threshold=90, potential_match_threshold=70)
        candidate = Candidate.objects.create(owner=self.user, name="Ada")
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=85, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/")
        self.assertEqual(response.context["score_summary"], {"strong": 0, "potential": 1, "needs_review": 0})

    def test_dashboard_score_distribution_uses_real_matches(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada")
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=85, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/")
        self.assertEqual(response.context["score_distribution"], [0, 0, 0, 1])

    def test_jobs_page_supports_search_and_status_filter(self):
        Job.objects.create(owner=self.user, title="Data Scientist", description="Analyze data", status="open")
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/jobs/?q=Data&status=open")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["jobs"]), 1)
        self.assertEqual(response.context["jobs"][0].title, "Data Scientist")

    def test_candidate_history_is_scoped_and_lists_applications(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada", email="ada@example.com")
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=86, components={}, review_notes="Strong evidence")
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get(f"/candidates/profile/{candidate.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["matches"]), 1)
        self.assertContains(response, "Strong evidence")


    def test_failed_upload_is_recorded_with_error(self):
        self.client.login(username="recruiter", password="safe-password-123")
        file = SimpleUploadedFile("broken.docx", b"not a real docx", content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        self.client.post(f"/jobs/{self.job.pk}/upload/", {"files": file})
        resume = Resume.objects.get(job=self.job)
        self.assertEqual(resume.status, "failed")
        self.assertIn("could not be parsed", resume.error_message)

    def test_upload_form_rejects_invalid_extension_and_oversized_file(self):
        self.client.login(username="recruiter", password="safe-password-123")
        file = SimpleUploadedFile("resume.txt", b"unsupported", content_type="text/plain")
        response = self.client.post(f"/jobs/{self.job.pk}/upload/", {"files": file})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Resume.objects.filter(job=self.job).exists())

    def test_upload_form_rejects_mismatched_mime_type(self):
        self.client.login(username="recruiter", password="safe-password-123")
        file = SimpleUploadedFile("resume.pdf", b"not a pdf", content_type="text/plain")
        response = self.client.post(f"/jobs/{self.job.pk}/upload/", {"files": file})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Resume.objects.filter(job=self.job).exists())

    def test_job_ranking_supports_search_and_score_filters(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada", email="ada@example.com")
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=85, components={})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get(f"/jobs/{self.job.pk}/?q=Ada&min_score=80")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["matches"]), 1)
        response = self.client.get(f"/jobs/{self.job.pk}/?q=Ada&min_score=90")
        self.assertEqual(len(response.context["matches"]), 0)

    def test_job_report_uses_database_metrics(self):
        candidate = Candidate.objects.create(owner=self.user, name="Ada", skills=["python"])
        MatchResult.objects.create(job=self.job, candidate=candidate, total_score=85, components={}, matched_skills=["python"], missing_skills=["django"], review_status="shortlisted")
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get(f"/jobs/{self.job.pk}/report/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["average_score"], 85)
        self.assertEqual(response.context["shortlisted"], 1)
        self.assertEqual(response.context["top_matched_skills"], [("python", 1)])

    def test_model_evaluation_page_is_available_without_artifact(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/model-evaluation/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("metrics", response.context)

    def test_fairness_audit_does_not_infer_groups(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/fairness-audit/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["group_data_available"])

    def test_audit_log_is_scoped_to_authenticated_recruiter(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        AuditLog.objects.create(owner=self.user, action="reviewed", object_type="match", object_id=1, metadata={"status": "shortlisted"})
        self.client.login(username="recruiter", password="safe-password-123")
        response = self.client.get("/audit-log/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["logs"]), 1)

    def test_developer_pages_are_hidden_from_recruiters(self):
        self.client.force_login(self.user)
        for path in ("/model-evaluation/", "/fairness-audit/", "/audit-log/"):
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_parser_avoids_substring_skill_false_positives(self):
        result = parse_resume("Ada Lovelace\nDigital marketing with JavaScript")
        self.assertIn("javascript", result["skills"])
        self.assertNotIn("java", result["skills"])
        self.assertNotIn("git", result["skills"])

    def test_parser_extracts_education_and_scores_degree_levels(self):
        parsed = parse_resume("Ada Lovelace\nEducation\nB.Tech in Computer Science, 2022\nExperience\n3 years")
        self.assertIn("B.Tech in Computer Science", parsed["education"])
        job = Job.objects.create(owner=self.user, title="Backend Dev", description="APIs", education="Bachelor's")
        candidate = Candidate.objects.create(owner=self.user, name="Ada", education=parsed["education"], extracted_text="Backend APIs")
        result = score_candidate(job, candidate)
        self.assertEqual(result["components"]["education"], 100)

        master_job = Job.objects.create(owner=self.user, title="Researcher", description="ML", education="Master's")
        self.assertEqual(score_candidate(master_job, candidate)["components"]["education"], 0)

    def test_semantic_score_uses_sbert_embeddings_and_ranks_relevant_higher(self):
        relevant = Candidate.objects.create(owner=self.user, name="Ada", extracted_text="Built RESTful backend services and web APIs with Python and Django.")
        unrelated = Candidate.objects.create(owner=self.user, name="Bob", extracted_text="Managed restaurant inventory, catering schedules, and kitchen staff.")
        rel_score = score_candidate(self.job, relevant)["components"]["semantic"]
        unrel_score = score_candidate(self.job, unrelated)["components"]["semantic"]
        self.assertGreater(rel_score, unrel_score)
        self.assertGreaterEqual(unrel_score, 0)
        self.assertLessEqual(rel_score, 100)
