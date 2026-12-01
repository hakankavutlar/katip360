from datetime import timedelta
from django.db.models import Q, F
from django.utils import timezone
from .models import OwnerResidence


def active_residences(site):
    today = timezone.localdate()
    return OwnerResidence.objects.filter(ownership__apartment__site=site, ownership__person__site=site, ownership__role='owner', ownership__started_on__lte=today).filter(Q(ownership__ended_on__isnull=True) | Q(ownership__ended_on__gte=today)).filter(Q(started_on__isnull=True) | Q(started_on__lte=today)).filter(Q(moved_out_on__isnull=True) | Q(moved_out_on__gt=today)).select_related('ownership__person')


def owner_periods(apartment):
    return OwnerResidence.objects.filter(ownership__apartment=apartment, ownership__person__site=apartment.site, ownership__role='owner').select_related('ownership__person')


def close_owner_periods(apartment, day, ownership=None):
    # Çıkış tarihi ilk oturulmayan gündür. Aynı gün giriş/çıkış kaydı saklanabilir.
    periods = owner_periods(apartment).filter(Q(moved_out_on__isnull=True) | Q(moved_out_on__gt=day))
    if ownership is not None:
        periods = periods.filter(ownership=ownership)
    # Daha önce kapanmış dönemleri normal işlemlerle geriye dönük değiştirme.
    if periods.filter(moved_out_on__isnull=False).exclude(started_on=F('moved_out_on')).exists():
        return False
    periods = periods.filter(moved_out_on__isnull=True)
    for period in periods:
        if (period.started_on or period.ownership.started_on) > day:
            return False
    periods.update(moved_out_on=day)
    return True


def residence_error(ownership, start, out, exclude=None):
    today = timezone.localdate()
    if start and (start < ownership.started_on or start > today):
        return 'Taşınma tarihi malik olma tarihi ile bugün arasında olmalıdır.'
    if out and (out > today and not (ownership.ended_on and out == ownership.ended_on + timedelta(days=1)) or out < (start or ownership.started_on)):
        return 'Çıkış tarihi başlangıçtan önce veya gelecekte olamaz.'
    if ownership.ended_on and (not out or out > ownership.ended_on + timedelta(days=1)):
        return 'Oturum, mülkiyetin bitişinden sonraya uzanamaz.'
    if out and start and out == start:
        return ''  # Aynı gün giriş/çıkış; gün bazında boş aralık.
    effective_start = start or ownership.started_on
    others = owner_periods(ownership.apartment).exclude(pk=exclude).exclude(started_on__isnull=False, started_on=F('moved_out_on')).filter(Q(moved_out_on__isnull=True) | Q(moved_out_on__gt=effective_start))
    if out:
        others = others.filter(Q(started_on__lt=out) | Q(started_on__isnull=True, ownership__started_on__lt=out))
    if others.exists():
        return 'Başka bir malik oturumuyla tarihler çakışıyor.'
    tenants = ownership.apartment.occupancies.filter(role='tenant').filter(Q(ended_on__isnull=True) | Q(ended_on__gte=effective_start))
    if out:
        tenants = tenants.filter(started_on__lt=out)
    if tenants.exists():
        return 'Kiracı oturumuyla tarihler çakışıyor.'
    return ''
