"""Kasa hareketleri kaynak işlemlerden türetilir; mahsuplar nakit hareketi değildir."""
from decimal import Decimal
from django.db.models import Q
from django.utils import timezone
from .models import TreasuryAccount, TreasuryTransfer, Payment, ExpensePayment
ZERO = Decimal('0.00')


def receipts(site):
    return Payment.objects.filter(apartment__site=site, person__site=site)


def disbursements(site):
    return ExpensePayment.objects.filter(expense__site=site)


def unassigned(site):
    return (receipts(site).filter(treasury_account__isnull=True,cancelled_at__isnull=True), disbursements(site).filter(treasury_account__isnull=True,cancelled_at__isnull=True,expense__cancelled_at__isnull=True))


def ledger(account):
    site=account.site
    entries=[]
    def add(day,stamp,kind,description,amount,user,url_name=None,url_args=(),reason=''):
        entries.append(dict(day=day,stamp=stamp,kind=kind,description=description,amount=amount,user=user,url_name=url_name,url_args=url_args,reason=reason))
    def event(obj,day,kind,description,amount,url_name,url_args):
        add(day,obj.created_at,kind,description,amount,obj.creator_name,url_name,url_args)
        if obj.cancelled_at:
            add(timezone.localtime(obj.cancelled_at).date(),obj.cancelled_at,'İptal',description,-amount,obj.canceller_name,url_name,url_args,obj.cancellation_reason)
    for p in receipts(site).filter(treasury_account=account,paid_on__gte=account.opening_on).select_related('apartment'):
        event(p,p.paid_on,'Tahsilat',f'Daire {p.apartment.number} · {p.person_name}',p.amount,'payment_detail',(p.pk,))
    for p in disbursements(site).filter(treasury_account=account,paid_on__gte=account.opening_on).select_related('expense'):
        event(p,p.paid_on,'Gider ödemesi',p.expense.description,-p.amount,'expense_detail',(p.expense_id,))
    for t in TreasuryTransfer.objects.filter(site=site,source__site=site,target__site=site).filter(Q(source=account)|Q(target=account)).select_related('source','target'):
        outgoing=t.source_id==account.pk
        event(t,t.moved_on,'Virman çıkışı' if outgoing else 'Virman girişi',f'{t.source.name} → {t.target.name} · {t.description}',-t.amount if outgoing else t.amount,'treasury_transfer_detail',(t.pk,))
    entries.sort(key=lambda e:(e['day'],e['stamp']))
    balance=account.opening_balance
    for e in entries:
        balance+=e['amount']; e['balance']=balance
    return entries,balance


def summary(site):
    rows=[]
    for account in TreasuryAccount.objects.filter(site=site):
        _,balance=ledger(account)
        rows.append(dict(account=account,balance=balance))
    return rows,sum((r['balance'] for r in rows),ZERO)
