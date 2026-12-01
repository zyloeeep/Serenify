from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def student_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.user.is_staff:
            return redirect("admin_home")
        return view(request, *args, **kwargs)
    return wrapper


def admin_required(view):
    """Staff-only pages (administrators and counselors).

    * Anonymous users go to the login page (and come back afterwards).
    * Students are sent to their own home page. They never see the page.
    * Which records a staff member may see inside the page is decided by the
      view itself (administrator vs counselor scope), never by this decorator.

    The redirect target is `student_home`, a route that always exists. It used
    to be "home", which is not routed in config/urls.py and made students hit
    NoReverseMatch (a 500 error) instead of being redirected.
    """
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if not (user.is_active and user.is_staff):
            return redirect("student_home")
        return view(request, *args, **kwargs)
    return wrapper
