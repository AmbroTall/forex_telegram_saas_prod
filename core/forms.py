from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)
    phone_number = forms.CharField(
        required=True, max_length=20, label='Phone Number',
        help_text='Required. Not verified yet — phone verification is coming in a future update.')

    class Meta:
        model = User
        fields = ('username', 'email', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control fx-form-control'})

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
        return user


class ContactForm(forms.Form):
    name = forms.CharField(max_length=100)
    email = forms.EmailField()
    message = forms.CharField(widget=forms.Textarea(attrs={'rows': 5}), max_length=4000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control fx-form-control'})


class ProfileForm(forms.ModelForm):
    phone_number = forms.CharField(required=True, max_length=20, label='Phone Number')
    telegram_username = forms.CharField(required=False, max_length=100, label='Telegram Username')
    mpesa_number = forms.CharField(required=False, max_length=20, label='M-Pesa Number')

    class Meta:
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, subscription=None, **kwargs):
        super().__init__(*args, **kwargs)
        if subscription is not None:
            self.fields['phone_number'].initial = subscription.phone_number
            self.fields['telegram_username'].initial = subscription.telegram_username
            self.fields['mpesa_number'].initial = subscription.mpesa_number
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control fx-form-control'})
