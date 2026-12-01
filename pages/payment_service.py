"""Tahsilat dağıtımı. Tüm yazma işlemleri aynı Site satırı kilidi altında yapılır."""
from decimal import Decimal
from django.db.models import F, Q, Sum, Value, DecimalField, ExpressionWrapper
from django.db.models.functions import Coalesce
from .models import Payment, PaymentAllocation, Debt, Occupancy

ZERO = Decimal('0.00')
MONEY = DecimalField(max_digits=18, decimal_places=2)


def site_payments(site):
    return Payment.objects.filter(apartment__site=site, person__site=site)


def payment_rows(qs):
    valid = Q(allocations__debt__cancelled_at__isnull=True, allocations__debt__apartment_id=F('apartment_id'), allocations__debt__person_id=F('person_id'), allocations__debt__batch__site_id=F('apartment__site_id'))
    return qs.annotate(applied_amount=Coalesce(Sum('allocations__amount', filter=valid), Value(ZERO), output_field=MONEY)).annotate(credit_amount=ExpressionWrapper(F('amount')-F('applied_amount'), output_field=MONEY))


def debt_rows(qs):
    valid = Q(allocations__payment__cancelled_at__isnull=True, allocations__payment__apartment_id=F('apartment_id'), allocations__payment__person_id=F('person_id'))
    return qs.annotate(paid_amount=Coalesce(Sum('allocations__amount', filter=valid), Value(ZERO), output_field=MONEY)).annotate(remaining=ExpressionWrapper(F('amount')-F('discount')-F('paid_amount'), output_field=MONEY))


def accounts(site, apartment=None):
    qs=Occupancy.objects.filter(apartment__site=site, person__site=site)
    if apartment: qs=qs.filter(apartment=apartment)
    pairs={}
    for o in qs.select_related('apartment','person').order_by('apartment__number','person__name','pk'):
        pairs[(o.apartment_id,o.person_id)]=(o.apartment,o.person)
    # Geçmiş ilişki düzeltildiğinde dahi finansal hesaplar erişilebilir kalsın.
    for model in (Debt, Payment):
        rows=model.objects.filter(apartment__site=site,person__site=site)
        if model is Debt: rows=rows.filter(batch__site=site)
        if apartment: rows=rows.filter(apartment=apartment)
        for o in rows.select_related('apartment','person'):
            pairs[(o.apartment_id,o.person_id)]=(o.apartment,o.person)
    return sorted(pairs.values(),key=lambda pair:(pair[0].number,pair[1].name,pair[1].pk))


def open_debts(site, apartment, person):
    return debt_rows(Debt.objects.filter(batch__site=site,apartment=apartment,person=person,cancelled_at__isnull=True)).filter(remaining__gt=0).order_by('due_on','issued_on','pk')


def distribute(payment, debts, available, day, user):
    for d in debts:
        amount=min(available,d.remaining)
        if amount>ZERO:
            PaymentAllocation.objects.create(payment=payment,debt=d,amount=amount,applied_on=day,created_by=user,creator_name=user.get_username())
            available-=amount
        if available<=ZERO: break
    return available
