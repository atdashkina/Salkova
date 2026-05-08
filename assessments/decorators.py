from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import Role


def is_platform_admin(user):
    if not user.is_authenticated:
        return False
    if user.is_staff or user.is_superuser:
        return True
    profile = getattr(user, 'profile', None)
    return bool(profile and profile.role == Role.ADMIN)


def admin_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_platform_admin(request.user):
            raise PermissionDenied('Нужна роль администратора.')
        return view_func(request, *args, **kwargs)
    return wrapper


def subject_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        if is_platform_admin(request.user):
            raise PermissionDenied('Администратор не проходит тест как испытуемый.')
        return view_func(request, *args, **kwargs)
    return wrapper
