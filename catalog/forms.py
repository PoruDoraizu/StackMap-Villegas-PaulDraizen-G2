from django import forms

from .models import Course, CourseOutcome, CredentialIssuer, Program

TEXTAREA = forms.Textarea(attrs={"rows": 3})


class ProgramForm(forms.ModelForm):
    class Meta:
        model = Program
        fields = ("code", "name", "description", "is_active")
        widgets = {"description": TEXTAREA}

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if Program.objects.filter(code__iexact=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A program with this code already exists.")
        return code


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ("program", "code", "title", "units", "description", "accepts_equivalency", "is_active")
        widgets = {"description": TEXTAREA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program"].queryset = Program.objects.order_by("code")

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()

    def clean(self):
        cleaned = super().clean()
        program, code = cleaned.get("program"), cleaned.get("code")
        if program and code:
            taken = Course.objects.filter(program=program, code__iexact=code).exclude(pk=self.instance.pk)
            if taken.exists():
                self.add_error("code", f"{program.code} already has a course with this code.")
        return cleaned


class CourseOutcomeForm(forms.ModelForm):
    class Meta:
        model = CourseOutcome
        fields = ("code", "description")
        widgets = {"description": TEXTAREA}
        labels = {"code": "Outcome code", "description": "Learning outcome"}

    def __init__(self, *args, course, **kwargs):
        super().__init__(*args, **kwargs)
        self.course = course

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        taken = CourseOutcome.objects.filter(course=self.course, code__iexact=code).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("This course already has an outcome with this code.")
        return code

    def save(self, commit=True):
        self.instance.course = self.course
        return super().save(commit)


class CredentialIssuerForm(forms.ModelForm):
    class Meta:
        model = CredentialIssuer
        fields = ("name", "issuer_type", "website", "description", "is_active")
        widgets = {"description": TEXTAREA}

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if CredentialIssuer.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An issuer with this name already exists.")
        return name
