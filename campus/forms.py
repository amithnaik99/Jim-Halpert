"""Forms for campus location management."""

from django import forms

from .models import CampusLocation


class CampusLocationForm(forms.ModelForm):
    class Meta:
        model = CampusLocation
        fields = [
            "name", "category", "description", "building", "floor", "room_number",
            "directions", "contact", "photo", "latitude", "longitude",
            "display_order", "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "building": forms.TextInput(attrs={"class": "form-control"}),
            "floor": forms.TextInput(attrs={"class": "form-control"}),
            "room_number": forms.TextInput(attrs={"class": "form-control"}),
            "directions": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "contact": forms.TextInput(attrs={"class": "form-control"}),
            "latitude": forms.NumberInput(attrs={"class": "form-control", "step": "0.000001"}),
            "longitude": forms.NumberInput(attrs={"class": "form-control", "step": "0.000001"}),
            "display_order": forms.NumberInput(attrs={"class": "form-control"}),
        }

    def clean(self):
        cleaned = super().clean()
        lat, lng = cleaned.get("latitude"), cleaned.get("longitude")
        if (lat is None) != (lng is None):
            raise forms.ValidationError("Provide both latitude and longitude, or leave both blank.")
        return cleaned
