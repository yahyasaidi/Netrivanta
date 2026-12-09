from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver

from apps.core.activity import log_activity


# Signals are used here specifically because login and logout events are raised by
# Django's own auth machinery, not by our code.  Using signals is the only way to
# hook into them without patching Django internals.
#
# Everywhere else in the project, services call log_activity() directly instead of
# using signals, so the call chain is easy to follow.


@receiver(user_logged_in)
def record_login(sender, request, user, **kwargs):
    log_activity(user, "auth.login", user, f"{user.username} signed in")


@receiver(user_logged_out)
def record_logout(sender, request, user, **kwargs):
    # user can be None if the session was already expired when logout was called.
    if user is not None:
        log_activity(user, "auth.logout", user, f"{user.username} signed out")
