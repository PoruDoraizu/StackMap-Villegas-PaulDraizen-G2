from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


class RegistrationForm(UserCreationForm):
    """Public sign-up form. New accounts are always student accounts."""

    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=True)
    email = forms.EmailField(required=True, help_text="Use an email address you can access.")
    student_number = forms.CharField(
        label="Student ID number", max_length=20, required=True, help_text="e.g. 2023-00123"
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("first_name", "last_name", "username", "email", "student_number", "contact_number")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email

    def clean_student_number(self):
        number = self.cleaned_data["student_number"].strip()
        if User.objects.filter(student_number__iexact=number).exists():
            raise forms.ValidationError("This student ID number is already registered.")
        return number

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.STUDENT
        if commit:
            user.save()
        return user


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Username or email",
        max_length=254,
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )

    error_messages = {
        "invalid_login": "Invalid username/email or password. Please try again.",
        "inactive": "This account has been deactivated. Please contact an administrator.",
    }

