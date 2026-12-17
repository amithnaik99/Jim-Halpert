"""Forms for administrator-recorded offline payments."""

from django import forms

from accounts.models import StudentProfile

from .models import PaymentMethod


class OfflinePaymentForm(forms.Form):
    """Record a counter/offline payment on behalf of a student."""

    student = forms.ModelChoiceField(
        queryset=StudentProfile.objects.all(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=0.01,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    method = forms.ChoiceField(
        choices=PaymentMethod.choices,
        initial=PaymentMethod.OFFLINE,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    notes = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Receipt reference / remarks (optional)"}
        ),
    )
