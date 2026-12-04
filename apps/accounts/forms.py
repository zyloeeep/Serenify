from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.forms import AuthenticationForm

STUDENT_ID_PLACEHOLDER = "024A-00000"  # example only, never a real account
EMAIL_PLACEHOLDER = "example@gmail.com"  # example only, never a real account


def normalize_student_id(value):
    """The Student ID is stored (as the username) trimmed and lower-case."""
    return (value or "").strip().lower()


def normalize_email(value):
    return (value or "").strip().lower()


def student_id_taken(value):
    """True when a real account already uses this Student ID (checks the database)."""
    value = normalize_student_id(value)
    return bool(value) and User.objects.filter(username__iexact=value).exists()


def email_taken(value):
    """True when a real account already uses this email (checks the database)."""
    value = normalize_email(value)
    return bool(value) and User.objects.filter(email__iexact=value).exists()


INPUT_CLASSES = (
    "w-full h-[50px] px-[18px] rounded-[10px] border-[1.5px] border-ink "
    "font-form text-sm text-ink placeholder:text-ink/60 "
    "focus:outline-none focus:ring-4 focus:ring-indigo-800/20"
)
class SignUpForm(forms.Form):
    name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            "placeholder": "Enter your name",
            "class": INPUT_CLASSES,
            "autocomplete": "name",
        }),
    )
    student_id = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            "placeholder": STUDENT_ID_PLACEHOLDER,
            "class": INPUT_CLASSES,
            "autocomplete": "off",
        }),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            "placeholder": EMAIL_PLACEHOLDER,
            "class": INPUT_CLASSES,
            "autocomplete": "email",
        }),
    )
    # strip=False: the login form does not strip either, so what is typed here is
    # exactly what must be typed to log in.
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(attrs={
            "placeholder": "Password",
            "class": INPUT_CLASSES,
            "autocomplete": "new-password",
        }),
    )
    confirm_password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(attrs={
            "placeholder": "Confirm Password",
            "class": INPUT_CLASSES,
            "autocomplete": "new-password",
        }),
    )

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_student_id(self):
        value = normalize_student_id(self.cleaned_data["student_id"])
        if student_id_taken(value):
            raise forms.ValidationError("This Student ID is already registered.")
        return value

    def clean_email(self):
        value = normalize_email(self.cleaned_data["email"])
        if email_taken(value):
            raise forms.ValidationError("This email is already registered.")
        return value

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get("password")
        confirm = cleaned.get("confirm_password")

        if pw and confirm and pw != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        elif pw:
            # Server-side rules (length, common/numeric, similarity to the other
            # details, and upper/lower/number/special). Never frontend-only.
            candidate = User(
                username=cleaned.get("student_id") or "",
                email=cleaned.get("email") or "",
                first_name=cleaned.get("name") or "",
            )
            try:
                validate_password(pw, user=candidate)
            except forms.ValidationError as e:
                self.add_error("password", e)
        return cleaned

class LoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(attrs={
            "placeholder": "Email or Student ID",
            "class": INPUT_CLASSES,
            "autocomplete": "username",
        }),
    )
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(attrs={
            "placeholder": "Password",
            "class": INPUT_CLASSES,
            "autocomplete": "current-password",
        }),
    )

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()