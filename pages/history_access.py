from time import time
from django.conf import settings
from django.utils.crypto import constant_time_compare


def history_unlocked(request):
    state = request.session.get('history_unlock', {})
    return (request.membership.role == 'manager' and state.get('site') == request.site.pk
            and state.get('user') == request.user.pk and state.get('until', 0) > time())


def unlock(request, pin):
    now = time()
    attempts = request.session.get('history_attempts', {})
    if attempts.get('until', 0) > now and attempts.get('count', 0) >= 5:
        return 'Çok fazla hatalı deneme. 5 dakika sonra tekrar deneyin.'
    if attempts.get('until', 0) <= now:
        attempts = {'count': 0, 'until': now + 300}
    if not constant_time_compare(pin, settings.HISTORY_EDIT_PIN):
        attempts['count'] += 1
        request.session['history_attempts'] = attempts
        return 'Özel şifre hatalı.'
    request.session.pop('history_attempts', None)
    request.session['history_unlock'] = {'site': request.site.pk, 'user': request.user.pk, 'until': now + 900}
    return ''
