from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.views.decorators.http import require_POST
from .models import Membership

class SignIn(LoginView):
    template_name = 'registration/login.html'

class SignOut(LogoutView):
    pass

@require_POST
def switch_site(request):
    try:
        site_id = int(request.POST.get('site_id', ''))
    except (TypeError, ValueError):
        raise PermissionDenied('Geçersiz apartman.')
    if not Membership.objects.filter(user=request.user, site_id=site_id).exists():
        raise PermissionDenied('Bu apartmana erişim yetkiniz yok.')
    request.session['active_site_id'] = site_id
    request.session.pop('history_unlock', None)
    return redirect('dashboard')
