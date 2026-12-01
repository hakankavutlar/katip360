from functools import wraps
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from .models import Membership

class SiteAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        return self.get_response(request)
    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.resolver_match.url_name in {'login', 'logout'}:
            return None
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse('login'))
        memberships = Membership.objects.filter(user=request.user).select_related('site').order_by('site__name','site_id')
        active = memberships.filter(site_id=request.session.get('active_site_id')).first() or memberships.first()
        if not active:
            raise PermissionDenied('Bu kullanıcıya apartman yetkisi atanmadı.')
        request.membership = active
        request.site = active.site
        request.memberships = memberships
        request.session['active_site_id'] = active.site_id
        return None

def manager_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.membership.role != Membership.Role.MANAGER:
            raise PermissionDenied('Bu işlem yalnızca yöneticilere açıktır.')
        return view(request, *args, **kwargs)
    return wrapped
