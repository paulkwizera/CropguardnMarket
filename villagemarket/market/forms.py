"""Forms the sellers fill in on the website.

A form does three jobs:
1. It draws the input boxes in the template ({{ form.name }}).
2. It checks what the user typed (form.is_valid()).
3. It gives you clean data back (form.cleaned_data).
"""

from django import forms
from django.contrib.auth.models import User
from django.core.files.uploadedfile import UploadedFile

from .models import Product
from .photos import shrink_photo

MAX_PHOTO_MB = 10
NOT_A_PHOTO = "Iyi dosiye si ifoto, cyangwa yarangiritse. Hitamo indi."


class PhotoInput(forms.ClearableFileInput):
    """The photo box, drawn with our own template so it can show the picture."""

    template_name = "market/photo_input.html"


class RegisterForm(forms.Form):
    """Sign-up form for a new seller (umuhinzi).

    This is a plain Form (not a ModelForm) because it fills TWO models:
    the User (login account) and the Seller (the farmer's details).
    """

    username = forms.CharField(label="Izina ukoresha winjira", max_length=30)
    password1 = forms.CharField(label="Ijambo ry'ibanga", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Ongera wandike ijambo ry'ibanga", widget=forms.PasswordInput)
    name = forms.CharField(label="Amazina yawe", max_length=100)
    phone = forms.CharField(label="Nimero ya telefoni (MoMo)", max_length=20)
    village = forms.CharField(label="Umudugudu", max_length=100, initial="Kavumu")

    def clean_username(self):
        # Runs automatically for the "username" field when you call form.is_valid().
        username = self.cleaned_data["username"]
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Iri zina ryarafashwe. Hitamo irindi.")
        return username

    def clean(self):
        # Runs after all the single fields: good for checks that need two fields.
        data = super().clean()
        p1 = data.get("password1")
        p2 = data.get("password2")
        if p1 and len(p1) < 8:
            self.add_error("password1", "Ijambo ry'ibanga rigomba kugira nibura inyuguti 8.")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Amagambo y'ibanga ntabwo ahura.")
        return data


class ProductForm(forms.ModelForm):
    """Add or edit a crop for sale.

    A ModelForm builds its fields from the model, so we only list
    which fields to show and how to label them.
    """

    class Meta:
        model = Product
        fields = ["name", "categories", "description", "photo", "unit", "price", "quantity", "is_available"]
        labels = {
            "name": "Izina ry'igihingwa",
            "categories": "Ibyiciro",
            "description": "Ibisobanuro",
            "photo": "Ifoto",
            "unit": "Igipimo",
            "price": "Igiciro kuri buri gipimo (RWF)",
            "quantity": "Ingano ufite",
            "is_available": "Kiraboneka ubu",
        }
        help_texts = {
            "name": "Urugero: Ibishyimbo, Ibirayi, Ibitoki",
            "categories": "Ushobora guhitamo byinshi.",
            "photo": "Si itegeko, ariko ifoto ifasha abaguzi kubona ibyo ugurisha.",
        }
        widgets = {
            # Tick boxes are easier than a multi-select list for many-to-many.
            "categories": forms.CheckboxSelectMultiple,
            "description": forms.Textarea(attrs={"rows": 3}),
            # accept= makes a phone offer its camera and gallery.
            "photo": PhotoInput(attrs={"accept": "image/*"}),
        }
        error_messages = {
            "photo": {"invalid_image": NOT_A_PHOTO, "empty": NOT_A_PHOTO},
        }

    def clean_photo(self):
        photo = self.cleaned_data["photo"]
        # Only a NEW photo needs work. When editing without choosing one,
        # this is the photo saved before (or False if they ticked "Kuraho ifoto").
        if not isinstance(photo, UploadedFile):
            return photo
        if photo.size > MAX_PHOTO_MB * 1024 * 1024:
            raise forms.ValidationError(f"Ifoto iraremereye cyane. Ntigomba kurenza MB {MAX_PHOTO_MB}.")
        try:
            return shrink_photo(photo)
        except OSError:  # the file starts like a photo but is damaged
            raise forms.ValidationError(NOT_A_PHOTO)
