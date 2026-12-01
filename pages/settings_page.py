from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods
from .access import manager_required
from .history_access import history_unlocked, unlock
from .models import HistoryChange

@require_http_methods(['GET'])
def index(request):
    return render(request, 'pages/settings.html', {'active':'settings', 'page_title':'Ayarlar', 'history_unlocked':history_unlocked(request)})

@manager_required
@require_http_methods(['GET', 'POST'])
def history_settings(request):
    error = ''
    if request.method == 'POST':
        if request.POST.get('action') == 'lock':
            request.session.pop('history_unlock', None)
            return redirect('history_settings')
        error = unlock(request, request.POST.get('pin', ''))
        if not error:
            return redirect('history_settings')
    return render(request, 'pages/history_settings.html', {'active':'settings', 'page_title':'Geçmiş Bilgileri Değiştirme', 'unlocked':history_unlocked(request), 'error':error, 'changes':HistoryChange.objects.filter(apartment__site=request.site).select_related('apartment')[:50] if history_unlocked(request) else []})
