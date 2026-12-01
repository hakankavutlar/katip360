"""Apartman bazında, rapor bitiş tarihi itibarıyla geçerli finansal kayıtlar."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from django.db.models import F, Q, Sum
from .debt_service import site_debts, ZERO
from .payment_service import site_payments
from .models import Expense, ExpensePayment, PaymentAllocation


def active_at(end, prefix=''):
    field = prefix + 'cancelled_at'
    return Q(**{field+'__isnull': True}) | Q(**{field+'__date__gt': end})


def month_start(day):
    return day.replace(day=1)


def next_month(day):
    return date(day.year+1, 1, 1) if day.month == 12 else date(day.year, day.month+1, 1)


def default_start(day):
    index = day.year*12 + day.month-1 - 5
    return date(index//12, index%12+1, 1)


def financial_report(site, start, end):
    debts = site_debts(site).filter(active_at(end), issued_on__lte=end)
    receipts = site_payments(site).filter(active_at(end), paid_on__lte=end)
    expenses = Expense.objects.filter(active_at(end), site=site, issued_on__lte=end)
    payouts = ExpensePayment.objects.filter(active_at(end), active_at(end,'expense__'), expense__site=site, expense__issued_on__lte=end, paid_on__lte=end)
    allocations = PaymentAllocation.objects.filter(debt__in=debts, payment__in=receipts, applied_on__lte=end, payment__apartment_id=F('debt__apartment_id'), payment__person_id=F('debt__person_id'))
    allocated = dict(allocations.values('debt_id').annotate(total=Sum('amount')).values_list('debt_id','total'))
    paid_expenses = dict(payouts.values('expense_id').annotate(total=Sum('amount')).values_list('expense_id','total'))
    keys = ('gross','discount','billed','collected','receipts','expenses','payouts','net')
    months = {}
    cursor = month_start(start)
    while cursor <= end:
        months[cursor] = dict(month=cursor, **{k: ZERO for k in keys})
        cursor = next_month(cursor)
    categories = defaultdict(lambda: ZERO)
    debt_categories = defaultdict(lambda: ZERO)
    unassigned_in = unassigned_out = ZERO
    remaining = overdue = expense_remaining = advance = ZERO
    for d in debts:
        paid = allocated.get(d.pk,ZERO)
        remaining += d.net_amount-paid
        if d.due_on < end:
            overdue += d.net_amount-paid
        if d.issued_on >= start:
            m = months[month_start(d.issued_on)]
            m['gross'] += d.amount
            m['discount'] += d.discount
            m['billed'] += d.net_amount
            m['collected'] += paid
            debt_categories[d.get_category_display()] += d.net_amount
    advance = sum((p.amount for p in receipts),ZERO)-sum(allocated.values(),ZERO)
    for p in receipts.filter(paid_on__gte=start).select_related('treasury_account'):
        months[month_start(p.paid_on)]['receipts'] += p.amount
        if not p.treasury_account_id or p.treasury_account.site_id != site.pk or p.paid_on < p.treasury_account.opening_on:
            unassigned_in += p.amount
    for e in expenses:
        expense_remaining += e.amount-paid_expenses.get(e.pk,ZERO)
        if e.issued_on >= start:
            months[month_start(e.issued_on)]['expenses'] += e.amount
            categories[e.category] += e.amount
    for p in payouts.filter(paid_on__gte=start).select_related('treasury_account'):
        months[month_start(p.paid_on)]['payouts'] += p.amount
        if not p.treasury_account_id or p.treasury_account.site_id != site.pk or p.paid_on < p.treasury_account.opening_on:
            unassigned_out += p.amount
    def rate(paid, billed):
        return (paid*100/billed).quantize(Decimal('0.1')) if billed else None
    rows = list(months.values())
    scale = max([ZERO]+[max(r['receipts'],r['payouts']) for r in rows])
    for r in rows:
        r['net'] = r['receipts']-r['payouts']
        r['rate'] = rate(r['collected'],r['billed'])
        # HTML progress uses integers, not locale-dependent CSS decimal strings.
        r['receipt_bar'] = int(r['receipts']*100/scale) if scale else 0
        r['payout_bar'] = int(r['payouts']*100/scale) if scale else 0
        r['partial'] = r['month'] < start or next_month(r['month'])-timedelta(days=1) > end
    total = {k:sum((r[k] for r in rows),ZERO) for k in keys}
    total['rate'] = rate(total['collected'],total['billed'])
    def breakdown(values):
        total = sum(values.values(),ZERO)
        return [dict(name=name,amount=amount,share=rate(amount,total),bar=int(amount*100/total) if total else 0) for name,amount in sorted(values.items(),key=lambda x:(-x[1],x[0]))]
    return dict(rows=rows,total=total,expense_categories=breakdown(categories),debt_categories=breakdown(debt_categories),remaining=remaining,overdue=overdue,expense_remaining=expense_remaining,advance=advance,unassigned_in=unassigned_in,unassigned_out=unassigned_out)
