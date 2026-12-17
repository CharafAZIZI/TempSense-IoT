from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import ConfigurationSeuils, Operateur
from .validators import valider_telephone

User = get_user_model()

ROLES_GERABLES = [
    (Operateur.Role.TECH.value, Operateur.Role.TECH.label),
    (Operateur.Role.MANAGER.value, Operateur.Role.MANAGER.label),
    (Operateur.Role.CEO.value, Operateur.Role.CEO.label),
]


class ConfigurationSeuilsForm(forms.ModelForm):
    class Meta:
        model = ConfigurationSeuils
        fields = [
            "temperature_min",
            "temperature_max",
            "humidity_min",
            "humidity_max",
        ]
        widgets = {
            "temperature_min": forms.NumberInput(attrs={"step": "0.1"}),
            "temperature_max": forms.NumberInput(attrs={"step": "0.1"}),
            "humidity_min": forms.NumberInput(attrs={"step": "0.1"}),
            "humidity_max": forms.NumberInput(attrs={"step": "0.1"}),
        }


class CompteCreationForm(forms.Form):
    username = forms.CharField(
        label="Nom d'utilisateur", max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    first_name = forms.CharField(
        label="Prénom", max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        label="Nom", max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email", required=False,
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    telephone = forms.CharField(
        label="Téléphone", max_length=25,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    role = forms.ChoiceField(
        label="Rôle", choices=ROLES_GERABLES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    password1 = forms.CharField(
        label="Mot de passe", widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    password2 = forms.CharField(
        label="Confirmation du mot de passe",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )

    def clean_telephone(self):
        valeur = self.cleaned_data["telephone"]
        valider_telephone(valeur)
        return valeur.strip()

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Ce nom d'utilisateur existe déjà.")
        return username

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
        if p1:
            utilisateur_temporaire = User(username=cleaned.get("username", ""))
            try:
                validate_password(p1, utilisateur_temporaire)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self):
        utilisateur = User.objects.create_user(
            username=self.cleaned_data["username"],
            password=self.cleaned_data["password1"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            email=self.cleaned_data["email"],
            is_active=True,
        )
        return Operateur.objects.create(
            user=utilisateur,
            role=self.cleaned_data["role"],
            telephone=self.cleaned_data["telephone"],
        )


class CompteModificationForm(forms.Form):
    username = forms.CharField(
        label="Nom d'utilisateur", max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    first_name = forms.CharField(
        label="Prénom", max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        label="Nom", max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email", required=False,
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    telephone = forms.CharField(
        label="Téléphone", max_length=25,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    role = forms.ChoiceField(
        label="Rôle", choices=ROLES_GERABLES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, operateur=None, **kwargs):
        self.operateur = operateur
        super().__init__(*args, **kwargs)
        if operateur is not None:
            initial = {
                "username": operateur.user.username,
                "first_name": operateur.user.first_name,
                "last_name": operateur.user.last_name,
                "email": operateur.user.email,
                "telephone": operateur.telephone,
                "role": operateur.role,
            }
            self.initial.update(initial)

    def clean_telephone(self):
        valeur = self.cleaned_data["telephone"]
        valider_telephone(valeur)
        return valeur.strip()

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        qs = User.objects.filter(username__iexact=username)
        if self.operateur is not None:
            qs = qs.exclude(pk=self.operateur.user_id)
        if qs.exists():
            raise forms.ValidationError("Ce nom d'utilisateur existe déjà.")
        return username

    def save(self):
        operateur = self.operateur
        utilisateur = operateur.user
        utilisateur.username = self.cleaned_data["username"]
        utilisateur.first_name = self.cleaned_data["first_name"]
        utilisateur.last_name = self.cleaned_data["last_name"]
        utilisateur.email = self.cleaned_data["email"]
        utilisateur.save()
        operateur.telephone = self.cleaned_data["telephone"]
        operateur.role = self.cleaned_data["role"]
        operateur.save()
        return operateur


class ReinitialiserMotDePasseForm(forms.Form):
    password1 = forms.CharField(
        label="Nouveau mot de passe",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    password2 = forms.CharField(
        label="Confirmation",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, utilisateur=None, **kwargs):
        self.utilisateur = utilisateur
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
        if p1:
            try:
                validate_password(p1, self.utilisateur)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self):
        self.utilisateur.set_password(self.cleaned_data["password1"])
        self.utilisateur.save(update_fields=["password"])
