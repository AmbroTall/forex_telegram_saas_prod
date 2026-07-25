from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class EmailOrUsernameModelBackend(ModelBackend):
    """Lets the login form's single 'username' field match either the actual
    username or the account's email — users go through the password-reset
    flow by email and naturally expect to log back in with it, but Django's
    default AuthenticationForm only ever checks username."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        if username is None or password is None:
            return None
        UserModel = get_user_model()
        user = UserModel._default_manager.filter(
            Q(username__iexact=username) | Q(email__iexact=username)
        ).order_by('id').first()
        if user is None:
            # Runs the hasher anyway so login timing doesn't reveal whether
            # the identifier exists (same trick ModelBackend.authenticate uses).
            UserModel().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
