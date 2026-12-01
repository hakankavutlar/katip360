"""Salt okunur, işlem tarihi esaslı kişi/daire hesap ekstresi."""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from django.utils import timezone
from .debt_service import site_debts, money
from .payment_service import site_payments, ZERO
from .models import PaymentAllocation


@dataclass
class Movement:
    day: date
    recorded: datetime
    order: int
    key: int
    kind: str
    description: str
    actor: str
    debt_delta: Decimal = ZERO
    advance_delta: Decimal = ZERO
    payment_id: int | None = None
    debit: Decimal = field(init=False, default=ZERO)
    credit: Decimal = field(init=False, default=ZERO)
    remaining: Decimal = field(init=False, default=ZERO)
    advance: Decimal = field(init=False, default=ZERO)
    balance: Decimal = field(init=False, default=ZERO)

    def __post_init__(self):
        delta = self.debt_delta - self.advance_delta
        self.debit = max(delta, ZERO)
        self.credit = max(-delta, ZERO)


def statement(site, apartment, person, start=None, end=None):
    debts = list(site_debts(site).filter(apartment=apartment, person=person).select_related('batch'))
    payments = list(site_payments(site).filter(apartment=apartment, person=person))
    allocations = list(PaymentAllocation.objects.filter(payment_id__in=[p.pk for p in payments], debt_id__in=[d.pk for d in debts]).select_related('debt'))
    by_payment = {}
    events = []
    for d in debts:
        label = f'#{d.pk} · {d.get_category_display()} · {d.description}'
        events.append(Movement(d.issued_on, d.batch.created_at, 0, d.pk, 'Borç', label, d.batch.creator_name, debt_delta=d.amount))
        if d.discount:
            events.append(Movement(d.issued_on, d.batch.created_at, 1, d.pk, 'İndirim', f'{label} · {d.discount_reason}', d.batch.creator_name, debt_delta=-d.discount))
        if d.cancelled_at:
            events.append(Movement(timezone.localdate(d.cancelled_at), d.cancelled_at, 5, d.pk, 'Borç iptali', f'{label} · {d.cancellation_reason}', d.canceller_name, debt_delta=-d.net_amount))
    for a in allocations:
        by_payment.setdefault(a.payment_id, []).append(a)
        events.append(Movement(a.applied_on, a.created_at, 3, a.pk, 'Borç mahsup', f'Borç #{a.debt_id} · {a.debt.description} · {money(a.amount)}', a.creator_name, debt_delta=-a.amount, advance_delta=-a.amount, payment_id=a.payment_id))
    for p in payments:
        label = ' · '.join(filter(None, [f'#{p.pk}', p.get_method_display(), p.reference, p.description]))
        events.append(Movement(p.paid_on, p.created_at, 2, p.pk, 'Tahsilat', label, p.creator_name, advance_delta=p.amount, payment_id=p.pk))
        if p.cancelled_at:
            allocated = sum((a.amount for a in by_payment.get(p.pk, [])), ZERO)
            events.append(Movement(timezone.localdate(p.cancelled_at), p.cancelled_at, 4, p.pk, 'Tahsilat iptali', f'{label} · {p.cancellation_reason}', p.canceller_name, debt_delta=allocated, advance_delta=allocated-p.amount, payment_id=p.pk))
    events.sort(key=lambda e: (e.day, e.recorded, e.order, e.key))
    remaining = advance = opening_debt = opening_advance = ZERO
    rows = []
    for e in events:
        if end and e.day > end:
            break
        remaining += e.debt_delta
        advance += e.advance_delta
        if start and e.day < start:
            opening_debt, opening_advance = remaining, advance
            continue
        e.remaining, e.advance, e.balance = remaining, advance, remaining-advance
        rows.append(e)
    return dict(rows=rows, opening_debt=opening_debt, opening_advance=opening_advance,
                opening_balance=opening_debt-opening_advance, remaining=remaining, advance=advance,
                balance=remaining-advance, debit_total=sum((e.debit for e in rows),ZERO),
                credit_total=sum((e.credit for e in rows),ZERO))
