from django import forms
from django.db.models import Q

from catalog.models import CredentialIssuer

from .models import CredentialOutcome, Microcredential

MAX_EVIDENCE_MB = 5


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class MicrocredentialForm(forms.ModelForm):
    class Meta:
        model = Microcredential
        fields = (
            "title", "issuer", "credential_number", "completion_date", "expiry_date",
            "learning_hours", "verification_url", "evidence", "description",
        )
        widgets = {
            "completion_date": DateInput(),
            "expiry_date": DateInput(),
            "description": forms.Textarea(attrs={"rows": 3}),
            "evidence": forms.ClearableFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only active issuers can be picked, but keep the current one when editing.
        active = Q(is_active=True)
        if self.instance.pk:
            active |= Q(pk=self.instance.issuer_id)
        self.fields["issuer"].queryset = CredentialIssuer.objects.filter(active)
        self.fields["issuer"].help_text = "Not listed? Ask an administrator to add the issuer."

    def clean_evidence(self):
        evidence = self.cleaned_data.get("evidence")
        if evidence and hasattr(evidence, "size") and evidence.size > MAX_EVIDENCE_MB * 1024 * 1024:
            raise forms.ValidationError(f"The evidence file must be {MAX_EVIDENCE_MB} MB or smaller.")
        return evidence


class CredentialOutcomeForm(forms.ModelForm):
    class Meta:
        model = CredentialOutcome
        fields = ("description",)
        widgets = {"description": forms.Textarea(attrs={"rows": 2, "placeholder": "e.g. Configure VLANs on a switch"})}


CredentialOutcomeFormSet = forms.inlineformset_factory(
    Microcredential,
    CredentialOutcome,
    form=CredentialOutcomeForm,
    extra=2,
    min_num=1,
    validate_min=True,
    max_num=20,
    validate_max=True,
    can_delete=True,
)
