"""Borçların hesaplanması ve borçlu seçimi."""
from decimal import Decimal
from django.db.models import Q, F, Sum, Min
from django.utils import timezone, formats
from .models import Debt, Occupancy, OwnerResidence

ZERO = Decimal('0.00')


def money(value):
    return formats.number_format(value, decimal_pos=2, use_l10n=True, force_grouping=True) + ' TL'


def site_debts(site):
    return Debt.objects.filter(batch__site=site, apartment__site=site, person__site=site)


def balances(site):
    today = timezone.localdate()
    from .payment_service import debt_rows
    result = {}
    for d in debt_rows(site_debts(site).filter(cancelled_at__isnull=True)):
        row = result.setdefault(d.apartment_id, {'total':ZERO,'late':ZERO,'oldest':None})
        row['total'] += d.remaining
        if d.remaining > ZERO and d.due_on < today:
            row['late'] += d.remaining
            row['oldest'] = min(row['oldest'],d.due_on) if row['oldest'] else d.due_on
    return result


def recipients(site, day, target, apartment_ids):
    active = Occupancy.objects.filter(apartment__site=site, person__site=site, apartment_id__in=apartment_ids, started_on__lte=day).filter(Q(ended_on__isnull=True)|Q(ended_on__gte=day)).select_related('person','apartment').order_by('pk')
    by_apt = {}
    for o in active:
        by_apt.setdefault(o.apartment_id, {}).setdefault(o.role, []).append(o)
    # Eski, bilinmeyen taşınma tarihleri bugünkü oturum bilgisi olarak kullanılabilir;
    # geçmiş günlere otomatik olarak varsayım yapmayız.
    start_filter = Q(started_on__lte=day)
    if day == timezone.localdate():
        start_filter |= Q(started_on__isnull=True)
    periods = OwnerResidence.objects.filter(ownership__in=active.filter(role='owner')).filter(start_filter).filter(Q(moved_out_on__isnull=True)|Q(moved_out_on__gt=day))
    residing = set(periods.values_list('ownership_id',flat=True))
    result, skipped = [], []
    for aid in apartment_ids:
        roles = by_apt.get(aid,{})
        owners, tenants = roles.get('owner',[]), roles.get('tenant',[])
        if target == 'owner': choices = owners
        elif target == 'tenant': choices = tenants
        else: choices = tenants or [o for o in owners if o.pk in residing]
        if len(choices) == 1:
            result.append(choices[0])
        else:
            skipped.append(aid)
    return result, skipped
