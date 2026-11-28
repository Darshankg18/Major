from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.conf import settings
from .models import Candidate, Job, MatchResult, UserProfile

class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)
    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

class JobForm(forms.ModelForm):
    required_skills = forms.CharField(help_text="Comma-separated skills", required=False)
    preferred_skills = forms.CharField(help_text="Comma-separated skills", required=False)
    class Meta:
        model = Job
        fields = ("title", "department", "description", "required_skills", "preferred_skills",
                  "min_experience", "preferred_experience", "education", "certifications", "status")
        widgets = {"description": forms.Textarea(attrs={"rows": 7})}
    def clean_required_skills(self):
        value = self.cleaned_data.get("required_skills", "")
        return sorted({x.strip().lower() for x in value.split(",") if x.strip()})
    def clean_preferred_skills(self):
        value = self.cleaned_data.get("preferred_skills", "")
        return sorted({x.strip().lower() for x in value.split(",") if x.strip()})
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("required_skills", "preferred_skills"):
            if self.instance and isinstance(getattr(self.instance, name, None), list):
                self.initial[name] = ", ".join(getattr(self.instance, name))


class CandidateForm(forms.ModelForm):
    skills = forms.CharField(help_text="Comma-separated skills", required=False)

    class Meta:
        model = Candidate
        fields = ("name", "email", "phone", "education", "skills",
                  "experience_years", "certifications")
        widgets = {"education": forms.Textarea(attrs={"rows": 3}),
                   "certifications": forms.Textarea(attrs={"rows": 3})}

    def clean_skills(self):
        value = self.cleaned_data.get("skills", "")
        return sorted({skill.strip().lower() for skill in value.split(",") if skill.strip()})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if isinstance(self.instance.skills, list):
            self.initial["skills"] = ", ".join(self.instance.skills)


class ReviewForm(forms.ModelForm):
    class Meta:
        model = MatchResult
        fields = ("review_status", "review_notes")
        widgets = {"review_notes": forms.Textarea(attrs={
            "rows": 4,
            "placeholder": "Record the evidence and reasoning for this review decision.",
        })}


class SettingsForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ("strong_match_threshold", "potential_match_threshold", "theme")

    def clean(self):
        cleaned = super().clean()
        strong = cleaned.get("strong_match_threshold")
        potential = cleaned.get("potential_match_threshold")
        if strong is not None and potential is not None and strong <= potential:
            raise forms.ValidationError("Strong match threshold must be greater than potential match threshold.")
        return cleaned

class MultiFileInput(forms.FileInput):
    allow_multiple_selected = True


class MultiFileField(forms.FileField):
    widget = MultiFileInput

    def clean(self, data, initial=None):
        values = data if isinstance(data, (list, tuple)) else [data]
        cleaned = [super().clean(item, initial) for item in values if item]
        if not cleaned:
            raise forms.ValidationError("Select at least one resume.")
        errors = []
        for upload in cleaned:
            suffix = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
            if suffix not in {"pdf", "docx"}:
                errors.append(f"{upload.name}: only PDF and DOCX files are supported.")
            allowed_types = {
                "pdf": {"application/pdf"},
                "docx": {
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "application/octet-stream",
                },
            }
            if suffix in allowed_types and upload.content_type not in allowed_types[suffix]:
                errors.append(f"{upload.name}: the file content type does not match its extension.")
            if upload.size > settings.MAX_UPLOAD_SIZE:
                errors.append(f"{upload.name}: file exceeds the {settings.MAX_UPLOAD_SIZE // 1048576} MB limit.")
        if errors:
            raise forms.ValidationError(errors)
        return cleaned


class ResumeUploadForm(forms.Form):
    files = MultiFileField()
