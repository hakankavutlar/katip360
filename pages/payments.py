from django.db import transaction
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.core.exceptions import PermissionDenied
from .access import manager_required
from .history_access import history_unlocked
from .models import Site, Apartment, Person, Payment, PaymentAllocation
from .payment_service import site_payments, payment_rows, open_debts, accounts, distribute, ZERO
from .payment_forms import PaymentForm, CreditForm
from .debt_forms import CancelDebtForm
from .debt_service import money


def index(request):
    qs=site_payments(request.site).select_related('apartment','person')
    number=request.GET.get('daire','').strip(); query=request.GET.get('q','').strip(); status=request.GET.get('durum','')
    if number: qs=qs.filter(apartment__number=int(number)) if number.isdecimal() and len(number)<=9 else qs.none()
    if query: qs=qs.filter(Q(person_name__icontains=query)|Q(description__icontains=query)|Q(reference__icontains=query))
    if status=='cancelled': qs=qs.filter(cancelled_at__isnull=False)
    elif status=='active': qs=qs.filter(cancelled_at__isnull=True)
    rows=list(payment_rows(qs)); active=[p for p in rows if not p.cancelled_at]
    if status=='credit': rows=active=[p for p in active if p.credit_amount>ZERO]
    return render(request,'pages/payments.html',dict(active='payments',page_title='Ödemeler',payments=rows,number=number,query=query,status=status,total=money(sum((p.amount for p in active),ZERO)),applied=money(sum((p.applied_amount for p in active),ZERO)),credit=money(sum((p.credit_amount for p in active),ZERO))))


@manager_required
@require_http_methods(['GET'])
def choose(request,number=None):
    apartment=get_object_or_404(Apartment,site=request.site,number=number) if number is not None else None
    return render(request,'pages/payment_choose.html',dict(active='payments',page_title='Tahsilat yapılacak kişi',accounts=accounts(request.site,apartment)))


@manager_required
@require_http_methods(['GET','POST'])
def create(request,number,person_id):
    apartment=get_object_or_404(Apartment,site=request.site,number=number)
    person=get_object_or_404(Person,site=request.site,pk=person_id)
    if not any(p.pk==person.pk for a,p in accounts(request.site,apartment)): raise PermissionDenied('Kişi bu daireye bağlı değil.')
    with transaction.atomic():
        Site.objects.select_for_update().get(pk=request.site.pk)
        if request.method=='POST':
            from uuid import UUID
            try: token=UUID(request.POST.get('token',''))
            except (ValueError,TypeError): token=None
            if token:
                previous=site_payments(request.site).filter(apartment=apartment,person=person,token=token).first()
                if previous: return redirect('payment_detail',payment_id=previous.pk)
        debts=list(open_debts(request.site,apartment,person))
        selected=request.GET.get('borc')
        form=PaymentForm(request.POST if request.method=='POST' else None,debts=debts,site=request.site,selected=[selected] if selected else None)
        if request.method=='POST' and form.is_valid():
            data=form.cleaned_data; day=data['paid_on']
            targets=[d for d in debts if str(d.pk) in data['debts']]
            if day<timezone.localdate() and not history_unlocked(request): form.add_error('paid_on','Geçmiş işlem kilidini Ayarlar bölümünden açın.')
            elif day<data['treasury_account'].opening_on: form.add_error('treasury_account','Ödeme hesap açılışından önce olamaz.')
            elif any(d.issued_on>day for d in targets): form.add_error('debts','Ödeme tarihinde henüz oluşturulmamış borç seçilemez. Daha sonra avans olarak kullanabilirsiniz.')
            elif site_payments(request.site).filter(apartment=apartment,token=data['token']).exists(): form.add_error(None,'Bu işlem anahtarı daha önce kullanıldı. Sayfayı yeniden açın.')
            else:
                p=Payment.objects.create(apartment=apartment,person=person,person_name=person.name,amount=data['amount'],treasury_account=data['treasury_account'],paid_on=day,method=data['method'],reference=data['reference'],description=data['description'],token=data['token'],created_by=request.user,creator_name=request.user.get_username())
                distribute(p,targets,p.amount,day,request.user)
                return redirect('payment_detail',payment_id=p.pk)
    return render(request,'pages/payment_form.html',dict(active='payments',page_title='Yeni tahsilat',form=form,apartment=apartment,person=person))


def detail(request,payment_id):
    p=get_object_or_404(payment_rows(site_payments(request.site).select_related('apartment','person')),pk=payment_id)
    allocations=p.allocations.filter(debt__batch__site=request.site,debt__apartment=p.apartment,debt__person=p.person).select_related('debt')
    return render(request,'pages/payment_detail.html',dict(active='payments',page_title=f'Tahsilat #{p.pk}',payment=p,allocations=allocations))


@manager_required
@require_http_methods(['GET','POST'])
def apply_credit(request,payment_id):
    with transaction.atomic():
        Site.objects.select_for_update().get(pk=request.site.pk)
        p=get_object_or_404(payment_rows(site_payments(request.site).select_related('apartment','person')),pk=payment_id,cancelled_at__isnull=True)
        if p.credit_amount<=ZERO: return redirect('payment_detail',payment_id=p.pk)
        debts=list(open_debts(request.site,p.apartment,p.person)); form=CreditForm(request.POST if request.method=='POST' else None,debts=debts)
        if request.method=='POST' and form.is_valid():
            targets=[d for d in debts if str(d.pk) in form.cleaned_data['debts']]
            distribute(p,targets,p.credit_amount,timezone.localdate(),request.user)
            return redirect('payment_detail',payment_id=p.pk)
    return render(request,'pages/payment_credit.html',dict(active='payments',page_title='Avans kullan',payment=p,form=form))


@manager_required
@require_http_methods(['GET','POST'])
def cancel(request,payment_id):
    with transaction.atomic():
        Site.objects.select_for_update().get(pk=request.site.pk)
        p=get_object_or_404(site_payments(request.site),pk=payment_id)
        if p.cancelled_at: return redirect('payment_detail',payment_id=p.pk)
        if p.paid_on<timezone.localdate() and not history_unlocked(request): raise PermissionDenied('Geçmiş işlem kilidini açın.')
        form=CancelDebtForm(request.POST if request.method=='POST' else None)
        if request.method=='POST' and form.is_valid():
            p.cancelled_at=timezone.now(); p.cancelled_by=request.user; p.canceller_name=request.user.get_username(); p.cancellation_reason=form.cleaned_data['reason']
            p.save(update_fields=['cancelled_at','cancelled_by','canceller_name','cancellation_reason'])
            return redirect('payment_detail',payment_id=p.pk)
    return render(request,'pages/payment_cancel.html',dict(active='payments',page_title='Tahsilatı iptal et',payment=p,form=form))
