"""Forms for hostel applications, complaints and building/room management."""

from django import forms

from .models import HostelApplication, HostelBuilding, HostelComplaint, HostelRoom


class HostelApplicationForm(forms.ModelForm):
    """Room selection for a hostel application."""

    class Meta:
        model = HostelApplication
        fields = ["room"]
        widgets = {
            "room": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["room"].queryset = (
            HostelRoom.objects.filter(is_available=True, building__is_active=True)
            .select_related("building")
        )


class HostelComplaintForm(forms.ModelForm):
    """A student raises a maintenance or hostel-related complaint."""

    class Meta:
        model = HostelComplaint
        fields = ["building", "subject", "description"]
        widgets = {
            "building": forms.Select(attrs={"class": "form-select"}),
            "subject": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["building"].queryset = HostelBuilding.objects.filter(is_active=True)
        self.fields["building"].required = False


class HostelBuildingForm(forms.ModelForm):
    """Administrator form for a hostel building."""

    class Meta:
        model = HostelBuilding
        fields = [
            "name", "hostel_type", "description", "facilities", "rules",
            "mess_timings", "mess_charges", "warden_name", "warden_contact",
            "photo", "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "hostel_type": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "facilities": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "rules": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "mess_timings": forms.TextInput(attrs={"class": "form-control"}),
            "mess_charges": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "warden_name": forms.TextInput(attrs={"class": "form-control"}),
            "warden_contact": forms.TextInput(attrs={"class": "form-control"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class HostelRoomForm(forms.ModelForm):
    """Administrator form for a hostel room."""

    class Meta:
        model = HostelRoom
        fields = [
            "building", "room_number", "room_type", "total_beds",
            "occupied_beds", "rent_per_year", "photo", "is_available",
        ]
        widgets = {
            "building": forms.Select(attrs={"class": "form-select"}),
            "room_number": forms.TextInput(attrs={"class": "form-control"}),
            "room_type": forms.Select(attrs={"class": "form-select"}),
            "total_beds": forms.NumberInput(attrs={"class": "form-control"}),
            "occupied_beds": forms.NumberInput(attrs={"class": "form-control"}),
            "rent_per_year": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "is_available": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
