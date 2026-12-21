"""Forms the sellers fill in on the website.

A form does three jobs:
1. It draws the input boxes in the template ({{ form.name }}).
2. It checks what the user typed (form.is_valid()).
3. It gives you clean data back (form.cleaned_data).
"""

from django import forms
from django.contrib.auth.models import User
from django.core.files.uploadedfile import UploadedFile

from .models import Order, Product, Seller
from .phones import whatsapp_number
from .photos import shrink_photo

MAX_PHOTO_MB = 10
NOT_A_PHOTO = "Iyi dosiye si ifoto, cyangwa yarangiritse. Hitamo indi."


class PhotoInput(forms.ClearableFileInput):
    """The photo box, drawn with our own template so it can show the picture."""

    template_name = "market/photo_input.html"


def clean_photo_upload(photo):
    """Check a NEW photo and make it smaller. A photo saved before is returned as it is."""
    # When editing without choosing a photo, this is the one saved before
    # (or False if they ticked "Kuraho ifoto").
    if not isinstance(photo, UploadedFile):
        return photo
    if photo.size > MAX_PHOTO_MB * 1024 * 1024:
        raise forms.ValidationError(f"Ifoto iraremereye cyane. Ntigomba kurenza MB {MAX_PHOTO_MB}.")
    try:
        return shrink_photo(photo)
    except OSError:  # the file starts like a photo but is damaged
        raise forms.ValidationError(NOT_A_PHOTO)


def check_phone(text):
    """Refuse a number WhatsApp could not use."""
    if whatsapp_number(text) is None:
        raise forms.ValidationError("Andika nimero ya telefoni yo mu Rwanda, urugero 078 123 4567.")
    return text


class RegisterForm(forms.Form):
    """Sign-up form for everyone. It makes a login account, NOT a seller.

    To sell, they then fill in SellerApplicationForm and wait for the admin.
    """

    username = forms.CharField(label="Izina ukoresha winjira", max_length=30)
    password1 = forms.CharField(label="Ijambo ry'ibanga", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Ongera wandike ijambo ry'ibanga", widget=forms.PasswordInput)
    name = forms.CharField(label="Amazina yawe", max_length=100)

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


class SellerApplicationForm(forms.ModelForm):
    """A person asks to sell. The admin reads this before saying yes."""

    class Meta:
        model = Seller
        fields = ["name", "phone", "village", "about", "proof_photo"]
        labels = {
            "name": "Amazina yawe",
            "phone": "Nimero ya telefoni (MoMo)",
            "village": "Umudugudu",
            "about": "Uhinga iki, kandi uhinga he?",
            "proof_photo": "Ifoto y'ibihingwa byawe",
        }
        help_texts = {
            "phone": "Urugero: 078 123 4567",
            "proof_photo": "Fata ifoto y'umurima wawe cyangwa umusaruro wawe.",
        }
        widgets = {
            "about": forms.Textarea(attrs={"rows": 3}),
            "proof_photo": forms.FileInput(attrs={"accept": "image/*"}),
        }
        error_messages = {
            "proof_photo": {"invalid_image": NOT_A_PHOTO, "empty": NOT_A_PHOTO},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The admin may leave these empty, but a person asking to sell may not.
        self.fields["about"].required = True
        self.fields["proof_photo"].required = True

    def clean_phone(self):
        return check_phone(self.cleaned_data["phone"])

    def clean_proof_photo(self):
        return clean_photo_upload(self.cleaned_data["proof_photo"])


class SellerRulesForm(forms.Form):
    """After approval: accept the rules and say which number buyers can message."""

    whatsapp = forms.CharField(label="Nimero yawe ya WhatsApp", max_length=20)
    accept = forms.BooleanField(label="Nasomye amategeko kandi ndayemeye")

    def clean_whatsapp(self):
        return check_phone(self.cleaned_data["whatsapp"])


class OrderForm(forms.ModelForm):
    """A buyer orders one product. It needs the product, to check the stock."""

    wants_delivery = forms.TypedChoiceField(
        label="Uko bizakugeraho",
        choices=[("no", "Nzaza kubifata"), ("yes", "Ndashaka ko bizanwa aho ndi")],
        coerce=lambda answer: answer == "yes",  # "yes"/"no" -> True/False
        widget=forms.RadioSelect,
        help_text="Igiciro cyo kubizana mucyumvikanaho n'umuhinzi, bitewe n'intera n'uburemere.",
    )

    class Meta:
        model = Order
        fields = ["quantity", "buyer_name", "buyer_phone", "wants_delivery", "delivery_place"]
        labels = {
            "quantity": "Ingano ushaka",
            "buyer_name": "Amazina yawe",
            "buyer_phone": "Nimero ya telefoni yawe",
            "delivery_place": "Aho bizagezwa (niba ushaka ko bizanwa)",
        }
        help_texts = {"buyer_phone": "Umuhinzi azayibona kugira ngo akuvugishe."}

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.product = product
        self.fields["quantity"].widget.attrs.update(min=1, max=product.quantity)

    def clean_buyer_phone(self):
        return check_phone(self.cleaned_data["buyer_phone"])

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity > self.product.quantity:
            raise forms.ValidationError(f"Hasigaye {self.product.quantity} gusa.")
        return quantity

    def clean(self):
        data = super().clean()
        if data.get("wants_delivery") and not data.get("delivery_place"):
            self.add_error("delivery_place", "Andika aho bizagezwa.")
        return data


class DeliveryCostForm(forms.ModelForm):
    """The seller writes the delivery cost they agreed with the buyer."""

    class Meta:
        model = Order
        fields = ["delivery_cost"]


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
        return clean_photo_upload(self.cleaned_data["photo"])
