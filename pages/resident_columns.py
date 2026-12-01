"""Daire listesi sütunları ve kullanıcıya özel görünüm ayarları."""
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_http_methods
from .models import ResidentListPreference

# Anahtarlar sabit tutulur; finans modülü hazır olduğunda yeni sütunlar eklenebilir.
COLUMNS = {
    'number': 'Daire no',
    'owner_name': 'Ev sahibi',
    'name': 'Oturan kişi',
    'role': 'Tür',
    'debt_text': 'Kalan borç',
    'owner_since': 'Malik olma tarihi',
    'resident_since': 'Taşınma tarihi',
    'owner_phone': 'Ev sahibi telefonu',
    'owner_email': 'Ev sahibi e-posta',
    'resident_phone': 'Oturan kişi telefonu',
    'resident_email': 'Oturan kişi e-posta',
}
DEFAULT_VISIBLE = ['number', 'owner_name', 'name', 'role', 'debt_text']


def unique_known(values):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(v for v in values if isinstance(v, str) and v in COLUMNS))


def preferences(request):
    saved = ResidentListPreference.objects.filter(user=request.user, site=request.site).first()
    if saved is None:
        return list(COLUMNS), DEFAULT_VISIBLE.copy()
    order = unique_known(saved.column_order)
    order.extend(k for k in COLUMNS if k not in order)
    visible = unique_known(saved.visible_columns) or DEFAULT_VISIBLE.copy()
    return order, visible


def column_specs(order, visible):
    return [dict(key=k, label=COLUMNS[k], visible=k in visible) for k in order]


def list_url(query):
    url = reverse('residents')
    return url + ('?' + urlencode({'q': query}) if query else '')


@require_http_methods(['GET', 'POST'])
def configure(request):
    # Salt okunur üyeler de yalnızca kendi görünüm tercihlerini kaydedebilir.
    order, visible = preferences(request)
    query = request.GET.get('q', '') if request.method == 'GET' else request.POST.get('q', '')
    error = ''
    if request.method == 'POST':
        if request.POST.get('action') == 'reset':
            ResidentListPreference.objects.filter(user=request.user, site=request.site).delete()
            return redirect(list_url(query))
        submitted_order = request.POST.getlist('column_order')
        submitted_visible = request.POST.getlist('visible_columns')
        if len(submitted_order) != len(COLUMNS) or set(submitted_order) != set(COLUMNS):
            error = 'Sütun sırası geçersiz. Lütfen yeniden deneyin.'
        else:
            order = submitted_order
            visible = unique_known(submitted_visible)
            if not visible:
                error = 'En az bir sütun seçmelisiniz.'
            elif len(submitted_visible) != len(visible):
                error = 'Sütun seçimi geçersiz.'
            else:
                ResidentListPreference.objects.update_or_create(user=request.user, site=request.site, defaults={
                    'column_order': order, 'visible_columns': [k for k in order if k in visible],
                })
                return redirect(list_url(query))
    return render(request, 'pages/resident_columns.html', {
        'active': 'residents', 'page_title': 'Daire listesi özellikleri',
        'columns': column_specs(order, visible), 'query': query,
        'back_url': list_url(query), 'error': error,
    })
