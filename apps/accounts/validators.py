"""Password rules shared by the sign-up form, change-password and reset-password.

Registered in settings.AUTH_PASSWORD_VALIDATORS, so Django enforces them on the
server no matter how the request is sent. Together with Django's
MinimumLengthValidator (8 characters) every password needs:

  * at least 8 characters
  * one uppercase letter
  * one lowercase letter
  * one number
  * one special character (anything that is not a letter, number or space)

static/js/signup_validation.js shows the same five rules live while the user
types. Keep the two in step if a rule ever changes.
"""
from django.core.exceptions import ValidationError


def has_special_character(password):
    return any(not ch.isalnum() and not ch.isspace() for ch in password)


class PasswordComplexityValidator:
    def validate(self, password, user=None):
        problems = []
        if not any(ch.isupper() for ch in password):
            problems.append(ValidationError(
                "Password must contain at least one uppercase letter.",
                code="password_no_upper"))
        if not any(ch.islower() for ch in password):
            problems.append(ValidationError(
                "Password must contain at least one lowercase letter.",
                code="password_no_lower"))
        if not any(ch.isdecimal() for ch in password):
            problems.append(ValidationError(
                "Password must contain at least one number.",
                code="password_no_number"))
        if not has_special_character(password):
            problems.append(ValidationError(
                "Password must contain at least one special character, such as !@#$%^&*.",
                code="password_no_special"))
        if problems:
            raise ValidationError(problems)

    def get_help_text(self):
        return (
            "Your password must contain an uppercase letter, a lowercase letter, "
            "a number and a special character."
        )
