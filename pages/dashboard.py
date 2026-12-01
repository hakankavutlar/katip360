from django.shortcuts import render
from django.utils import timezone
from .models import Apartment
from .treasury_service import summary, unassigned
from .expense_service import expense_rows, totals as expense_totals
from .payment_service import site_payments, payment_rows
from .debt_service import balances, site_debts, money, ZERO


def index(request):
    apts=list(Apartment.objects.filter(site=request.site))
    totals=balances(request.site)
    today=timezone.localdate()
    attention=[]
    for a in apts:
        b=totals.get(a.pk,{})
        if b.get('late'):
            attention.append(dict(number=a.number,name='Gecikmiş: '+money(b['late']),debt_text=money(b['total']),tone='danger',days=(today-b['oldest']).days,late=b['late']))
    attention.sort(key=lambda r:r['late'],reverse=True)
    activities=[dict(title=f'Daire {d.apartment.number} · {d.get_category_display()}',subtitle=f'{d.person_name} · {d.batch.created_at:%d.%m.%Y}',amount=money(d.net_amount),tone='neutral',created=d.batch.created_at) for d in site_debts(request.site).filter(cancelled_at__isnull=True).select_related('apartment','batch').order_by('-batch__created_at','-pk')[:5]]
    receipts=list(payment_rows(site_payments(request.site).filter(cancelled_at__isnull=True).select_related('apartment')))
    activities += [dict(title=f'Daire {p.apartment.number} · Tahsilat',subtitle=f'{p.person_name} · {p.paid_on:%d.%m.%Y}',amount=money(p.amount),tone='success',created=p.created_at) for p in receipts]
    expense_list=list(expense_rows(request.site).filter(cancelled_at__isnull=True))
    activities += [dict(title=f'Gider · {e.category}',subtitle=f'{e.supplier} · {e.issued_on:%d.%m.%Y}',amount=money(e.amount),tone='neutral',created=e.created_at) for e in expense_list]
    activities=sorted(activities,key=lambda a:a['created'],reverse=True)[:5]
    _,cash_total=summary(request.site)
    incoming,outgoing=unassigned(request.site)
    return render(request,'pages/dashboard.html',dict(active='dashboard',page_title='Genel Bakış',apartment_count=len(apts),debt_total=money(sum((b['total'] for b in totals.values()),ZERO)),late_count=len(attention),paid_count=sum(not totals.get(a.pk,{}).get('total') for a in apts),attention=attention[:10],activities=activities,received_total=money(sum((p.amount for p in receipts),ZERO)),credit_total=money(sum((p.credit_amount for p in receipts),ZERO)),cash_total=money(cash_total),unassigned_count=incoming.count()+outgoing.count(),**expense_totals(expense_list)))
