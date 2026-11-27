from django import forms
from pathlib import Path
from django.utils import timezone
from .models import Doctor
from .files import detect


class Login(forms.Form):
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={"autocomplete": "username", "placeholder": "you@example.com"}
        ),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "placeholder": "Enter your password"}
        )
    )

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class Signup(Login):
    password = forms.CharField(
        min_length=10,
        max_length=128,
        help_text="Use at least 10 characters.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )


class Verify(forms.Form):
    code = forms.RegexField(
        r"^[0-9]{6}$",
        label="Verification code",
        max_length=6,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "placeholder": "6-digit code",
            }
        ),
    )


class HistoryForm(forms.Form):
    name = forms.CharField(label="Full name", max_length=160)
    date_of_birth = forms.DateField(
        label="Date of birth", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    gender = forms.ChoiceField(
        label="Gender",
        required=False,
        choices=[("", "Select"), ("Female", "Female"), ("Male", "Male"), ("Other", "Other")],
    )
    phone = forms.CharField(label="Phone number", required=False, max_length=40)
    address = forms.CharField(
        label="Address", required=False, max_length=500, widget=forms.Textarea(attrs={"rows": 2})
    )

    def clean_date_of_birth(self):
        value = self.cleaned_data["date_of_birth"]
        if value and value > timezone.localdate():
            raise forms.ValidationError("Choose a date of birth in the past.")
        return value.isoformat() if value else ""

    allergies = forms.CharField(
        required=False, max_length=8000, widget=forms.Textarea(attrs={"rows": 3})
    )
    illnesses = forms.CharField(
        label="Past illnesses",
        required=False,
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    medicines = forms.CharField(
        label="Current medicines",
        required=False,
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Leave unknown fields blank. Enter “None reported” when applicable.",
    )


class Upload(forms.Form):
    file = forms.FileField(
        label="Select a lab report",
        help_text="JPEG or PDF · Up to 10 MB (10,000,000 bytes)",
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,application/pdf"}),
    )

    def clean_file(self):
        file = self.cleaned_data["file"]
        self.contents = file.read()
        self.mime = detect(self.contents)
        suffix = Path(file.name).suffix.lower()
        allowed = (".jpg", ".jpeg") if self.mime == "image/jpeg" else (".pdf",)
        if suffix not in allowed:
            raise forms.ValidationError(
                "The filename extension must match its JPEG or PDF content."
            )
        return file


class VisitForm(forms.Form):
    token = forms.UUIDField(widget=forms.HiddenInput)
    date = forms.DateField(label="Visit date", widget=forms.DateInput(attrs={"type": "date"}))
    diagnosis = forms.CharField(max_length=4000)
    notes = forms.CharField(max_length=20000, widget=forms.Textarea(attrs={"rows": 4}))
    prescription = forms.CharField(
        max_length=12000,
        help_text="Enter “None prescribed” if appropriate.",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean_date(self):
        value = self.cleaned_data["date"]
        if value > timezone.localdate():
            raise forms.ValidationError("Choose today or an earlier visit date.")
        return value


class DoctorForm(forms.Form):
    name = forms.CharField(label="Doctor name", max_length=160)
    email = forms.EmailField(label="Email address")
    registration = forms.CharField(label="Registration reference", max_length=120)
    verified = forms.BooleanField(label="I have manually verified this registration reference.")


class Assignment(forms.Form):
    doctor = forms.ModelChoiceField(
        queryset=Doctor.objects.none(),
        label="Dedicated doctor",
        empty_label="Select an active doctor",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doctor"].queryset = (
            Doctor.objects.filter(account__is_active=True)
            .select_related("account")
            .order_by("account__name")
        )
        self.fields["doctor"].label_from_instance = lambda doctor: doctor.account.name


class UsageForm(forms.Form):
    start = forms.DateField(label="From", widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(label="To", widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["end"] < data["start"]:
            self.add_error("end", "Choose an end date on or after the start.")
        return data
