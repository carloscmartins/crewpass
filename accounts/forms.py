from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from .throttling import is_login_blocked, register_login_failure, reset_login_failures


class EmailAuthenticationForm(AuthenticationForm):
    throttled = False

    username = forms.EmailField(
        label='E-mail',
        widget=forms.EmailInput(
            attrs={
                'autofocus': True,
                'autocomplete': 'email',
                'class': 'form-control',
                'placeholder': 'voce@empresa.com.br',
            }
        ),
    )
    password = forms.CharField(
        label='Senha',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'autocomplete': 'current-password',
                'class': 'form-control',
                'placeholder': 'Sua senha',
            }
        ),
    )

    def clean(self):
        email = self.cleaned_data.get('username')
        if email and is_login_blocked(email):
            self.throttled = True
            raise ValidationError(
                'Muitas tentativas de acesso. Aguarde alguns minutos e tente novamente.',
                code='throttled',
            )
        try:
            cleaned_data = super().clean()
        except ValidationError:
            if email:
                register_login_failure(email)
            raise
        # A missing password skips authentication; only a real success clears the counter.
        if email and self.get_user() is not None:
            reset_login_failures(email)
        return cleaned_data
