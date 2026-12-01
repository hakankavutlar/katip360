from django.core import signing
from django.db import transaction
from django.db.models import Q, F
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.core.exceptions import PermissionDenied
from .access import manager_required
from .history_access import history_unlocked
from .models import Apartment, Debt, DebtBatch, Site, Occupancy
from .debt_forms import DebtForm, CancelDebtForm
from .payment_service import debt_rows
from .debt_service import site_debts, recipients, money, ZERO


def index(request):
    qs=site_debts(request.site).select_related('apartment','person','batch')
    number=request.GET.get('daire','').strip()
    if number:
        qs=qs.filter(apartment__number=int(number)) if number.isdecimal() and len(number)<=9 else qs.none()
    query=request.GET.get('q','').strip()
    if query: qs=qs.filter(Q(person_name__icontains=query)|Q(description__icontains=query)|Q(person__name__icontains=query))
    category=request.GET.get('kategori','')
    if category in Debt.Category.values: qs=qs.filter(category=category)
    qs=debt_rows(qs)
    status=request.GET.get('durum','')
    today=timezone.localdate()
    if status=='late': qs=qs.filter(cancelled_at__isnull=True,due_on__lt=today,remaining__gt=0)
    elif status=='open': qs=qs.filter(cancelled_at__isnull=True,remaining__gt=0)
    elif status=='paid': qs=qs.filter(cancelled_at__isnull=True,remaining=0)
    elif status=='cancelled': qs=qs.filter(cancelled_at__isnull=False)
    rows=list(qs)
    active=[d for d in rows if not d.cancelled_at]
    return render(request,'pages/debts.html',dict(active='debts',page_title='Borçlar',debts=rows,today=today,number=number,query=query,category=category,status=status,categories=Debt.Category.choices,total=money(sum((d.remaining for d in active),ZERO)),late=money(sum((d.remaining for d in active if d.due_on<today),ZERO)),discount_total=money(sum((d.discount for d in active),ZERO))))


def signature_data(data, targets, skipped, request):
    return dict(site=request.site.pk,user=request.user.pk,token=str(data['token']),target=data['target'],category=data['category'],description=data['description'],issued=str(data['issued_on']),due=str(data['due_on']),amount=str(data['amount']),discount=str(data['discount']),reason=data['discount_reason'],recipients=[[o.pk,o.person_id,o.apartment_id,o.role,o.person.name] for o in targets],skipped=skipped)


@manager_required
@require_http_methods(['GET','POST'])
def create(request, number=None):
    apartment=get_object_or_404(Apartment,site=request.site,number=number) if number is not None else None
    form=DebtForm(request.POST if request.method=='POST' else None,site=request.site,apartment=apartment)
    preview=None
    if request.method=='POST' and form.is_valid():
        data=form.cleaned_data
        if data['issued_on']<timezone.localdate() and not history_unlocked(request):
            form.add_error('issued_on','Geçmiş tarihli işlem için Ayarlar → Geçmiş Bilgileri Değiştirme kilidini açın.')
        else:
            with transaction.atomic():
                # Aynı apartmanda çift gönderim ve borçlandırma sırasında değişen ilişkiler önlenir.
                Site.objects.select_for_update().get(pk=request.site.pk)
                existing=DebtBatch.objects.filter(site=request.site,token=data['token']).first()
                if existing:
                    return redirect('debts')
                apts=list(Apartment.objects.select_for_update().filter(site=request.site).order_by('pk'))
                if data['target']=='individual':
                    o=Occupancy.objects.filter(pk=data['individual'].pk, apartment__site=request.site,person__site=request.site,started_on__lte=data['issued_on']).filter(Q(ended_on__isnull=True)|Q(ended_on__gte=data['issued_on'])).select_related('person','apartment').first()
                    targets,skipped=([o] if o else []),[]
                else:
                    targets,skipped=recipients(request.site,data['issued_on'],data['target'],[a.pk for a in apts])
                if not targets: form.add_error(None,'Bu seçimde borçlandırılabilecek kişi bulunamadı.')
                else:
                    payload=signature_data(data,targets,skipped,request)
                    confirmed=False
                    if request.POST.get('confirm'):
                        try: confirmed=signing.loads(request.POST.get('preview_token',''),salt='debt-preview-v1',max_age=900)==payload
                        except signing.BadSignature: pass
                        if not confirmed: form.add_error(None,'Önizleme değişti veya süresi doldu. Yeniden kontrol edin.')
                    if confirmed:
                        batch=DebtBatch.objects.create(token=data['token'],site=request.site,created_by=request.user,creator_name=request.user.get_username())
                        Debt.objects.bulk_create([Debt(batch=batch,apartment=o.apartment,person=o.person,person_name=o.person.name,role=o.role,category=data['category'],description=data['description'],issued_on=data['issued_on'],due_on=data['due_on'],amount=data['amount'],discount=data['discount'],discount_reason=data['discount_reason']) for o in targets])
                        return redirect('resident_detail',number=number) if apartment else redirect('debts')
                    preview=dict(targets=targets,skipped=[a.number for a in apts if a.pk in skipped],total=money((data['amount']-data['discount'])*len(targets)),per_person=money(data['amount']-data['discount']),token=signing.dumps(payload,salt='debt-preview-v1'),fields=[(k,request.POST.get(k,'')) for k in form.fields])
    return render(request,'pages/debt_form.html',dict(active='debts',page_title='Yeni borçlandırma',form=form,preview=preview,apartment=apartment))


@manager_required
@require_http_methods(['GET','POST'])
def cancel(request,debt_id):
    debt=get_object_or_404(site_debts(request.site),pk=debt_id)
    if debt.issued_on<timezone.localdate() and not history_unlocked(request): raise PermissionDenied('Geçmiş işlem kilidini açın.')
    form=CancelDebtForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            Site.objects.select_for_update().get(pk=request.site.pk)
            debt=get_object_or_404(site_debts(request.site).select_for_update(),pk=debt_id)
            if debt.allocations.filter(payment__cancelled_at__isnull=True).exists():
                form.add_error(None,"Bu borca bağlı aktif tahsilat var. Önce ilgili tahsilatı iptal edin; diğer borçlara etkisini kontrol edin.")
                return render(request,"pages/debt_cancel.html",dict(active="debts",page_title="Borcu iptal et",debt=debt,form=form))
            if not debt.cancelled_at:
                debt.cancelled_at=timezone.now(); debt.cancelled_by=request.user; debt.canceller_name=request.user.get_username(); debt.cancellation_reason=form.cleaned_data['reason']
                debt.save(update_fields=['cancelled_at','cancelled_by','canceller_name','cancellation_reason'])
        return redirect('debts')
    return render(request,'pages/debt_cancel.html',dict(active='debts',page_title='Borcu iptal et',debt=debt,form=form))
