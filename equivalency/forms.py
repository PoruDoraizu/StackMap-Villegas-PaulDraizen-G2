from django import forms
from django.db.models import Count

from catalog.models import Course

from .models import EquivalencyRequest, OutcomeMapping

Status = EquivalencyRequest.Status
DUPLICATE_MAPPING = "These two outcomes are already mapped. Edit the existing mapping instead."


def requestable_courses():
    """Courses students can request: active, open for equivalency, and with learning outcomes."""
    return (
        Course.objects.filter(is_active=True, accepts_equivalency=True, program__is_active=True)
        .annotate(outcome_total=Count("outcomes"))
        .filter(outcome_total__gt=0)
        .select_related("program")
    )


class CourseChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, course):
        return f"{course.program.code} · {course.code} – {course.title}"


class EquivalencyRequestForm(forms.ModelForm):
    course = CourseChoiceField(queryset=Course.objects.none(), label="Course to be credited")

    class Meta:
        model = EquivalencyRequest
        fields = ("microcredential", "course", "justification")
        labels = {"microcredential": "Microcredential"}
        widgets = {"justification": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, student, **kwargs):
        super().__init__(*args, **kwargs)
        self.student = student
        self.fields["microcredential"].queryset = student.microcredentials.select_related("issuer")
        self.fields["microcredential"].empty_label = "Choose one of your microcredentials"
        self.fields["course"].queryset = requestable_courses()
        self.fields["course"].empty_label = "Choose a course"

    def clean_justification(self):
        text = self.cleaned_data["justification"].strip()
        if len(text) < 30:
            raise forms.ValidationError("Please write at least 30 characters.")
        return text

    def clean(self):
        cleaned = super().clean()
        credential, course = cleaned.get("microcredential"), cleaned.get("course")
        if credential and credential.is_expired:
            self.add_error("microcredential", "This microcredential has expired and cannot be submitted.")
        if course:
            active = EquivalencyRequest.objects.filter(
                student=self.student, course=course,
                status__in=[Status.SUBMITTED, Status.UNDER_REVIEW, Status.APPROVED],
            ).exclude(pk=self.instance.pk)
            if active.exists():
                self.add_error(
                    "course",
                    f"You already have an open or approved request for {course.code}.",
                )
        return cleaned


class OutcomeMappingForm(forms.ModelForm):
    class Meta:
        model = OutcomeMapping
        fields = ("credential_outcome", "course_outcome", "level", "remarks")
        labels = {
            "credential_outcome": "Microcredential learning outcome",
            "course_outcome": "Course learning outcome",
        }
        widgets = {"remarks": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, equivalency_request, **kwargs):
        super().__init__(*args, **kwargs)
        self.equivalency_request = equivalency_request
        self.fields["credential_outcome"].queryset = equivalency_request.microcredential.outcomes.all()
        self.fields["course_outcome"].queryset = equivalency_request.course.outcomes.all()
        self.fields["course_outcome"].label_from_instance = lambda o: f"{o.code}: {o.description}"

    def clean(self):
        cleaned = super().clean()
        credential_outcome, course_outcome = cleaned.get("credential_outcome"), cleaned.get("course_outcome")
        if credential_outcome and course_outcome:
            duplicate = OutcomeMapping.objects.filter(
                request=self.equivalency_request,
                credential_outcome=credential_outcome,
                course_outcome=course_outcome,
            ).exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise forms.ValidationError(DUPLICATE_MAPPING)
        return cleaned


class DecisionForm(forms.ModelForm):
    decision = forms.ChoiceField(
        choices=[(Status.APPROVED, "Approve: credit the course"), (Status.DENIED, "Deny: do not credit the course")],
        widget=forms.RadioSelect,
    )

    class Meta:
        model = EquivalencyRequest
        fields = ("decision_remarks", "recommendation")
        labels = {"decision_remarks": "Remarks", "recommendation": "Recommendation"}
        help_texts = {
            "decision_remarks": "Explain the basis of the decision. The student will see this.",
            "recommendation": "Optional: e.g. remedial work, or another course this credential may fit.",
        }
        widgets = {
            "decision_remarks": forms.Textarea(attrs={"rows": 4}),
            "recommendation": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["decision_remarks"].required = True

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") == Status.APPROVED:
            if not self.instance.mappings.exists():
                raise forms.ValidationError("Map at least one learning outcome before approving.")
            missing = self.instance.uncovered_outcomes()
            if missing:
                codes = ", ".join(o.code for o in missing)
                raise forms.ValidationError(
                    f"Cannot approve: {codes} not yet covered by a full or partial mapping."
                )
        return cleaned
