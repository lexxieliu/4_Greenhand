from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter


class AccountAdapter(DefaultAccountAdapter):
    """Email sign-up goes through our own form (userprofile.views.signup_view), not allauth's."""

    def is_open_for_signup(self, request):
        return False


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    """...but a first Google sign-in creates the account."""

    def is_open_for_signup(self, request, sociallogin):
        return True
