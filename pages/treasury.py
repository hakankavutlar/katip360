from uuid import UUID
from django.db import transaction
from django.shortcuts import render,redirect,get_object_or_404
from django.core.exceptions import PermissionDenied
from django.views.decorators.http import require_safe,require_http_methods
from django.utils import timezone
from .access import manager_required
from .history_access import history_unlocked
from .models import Site,TreasuryAccount,TreasuryTransfer
from .treasury_forms import AccountForm,TransferForm,AccountChoice
from .treasury_service import summary,ledger,unassigned,receipts,disbursements
from .debt_forms import CancelDebtForm


def page(request,template,title,**context):
    return render(request,'pages/treasury_'+template+'.html',dict(active='treasury',page_title=title,**context))

def lock(request): Site.objects.select_for_update().get(pk=request.site.pk)

def transfers(site): return TreasuryTransfer.objects.filter(site=site,source__site=site,target__site=site)

@require_safe
def index(request):
    rows,total=summary(request.site); incoming,outgoing=unassigned(request.site)
    return page(request,'index','Kasa ve Banka',rows=rows,total=total,incoming=incoming,outgoing=outgoing,transfers=transfers(request.site).select_related('source','target')[:50])

@require_safe
def detail(request,account_id):
    account=get_object_or_404(TreasuryAccount,site=request.site,pk=account_id); entries,balance=ledger(account)
    return page(request,'detail',account.name,account=account,entries=entries,balance=balance)

@manager_required
@require_http_methods(['GET','POST'])
def create(request):
    with transaction.atomic():
        lock(request); form=AccountForm(request.POST if request.method=='POST' else None,site=request.site)
        if request.method=='POST' and form.is_valid():
            d=form.cleaned_data
            if d['opening_on']<timezone.localdate() and not history_unlocked(request): form.add_error('opening_on','Geçmiş işlem kilidini Ayarlar bölümünden açın.')
            else:
                a=TreasuryAccount.objects.create(site=request.site,creator_name=request.user.get_username(),**d)
                return redirect('treasury_detail',account_id=a.pk)
    return page(request,'form','Yeni hesap',form=form,heading='Yeni kasa / banka hesabı',note='Açılış bakiyesi, seçilen tarihin gün başındaki gerçek bakiyesidir. Önceki işlemleri tekrar bağlamayın.')

@manager_required
@require_http_methods(['GET','POST'])
def transfer(request):
    with transaction.atomic():
        lock(request)
        if request.method=='POST':
            try: token=UUID(request.POST.get('token',''))
            except (TypeError,ValueError): token=None
            prior=transfers(request.site).filter(token=token).first() if token else None
            if prior: return redirect('treasury_transfer_detail',transfer_id=prior.pk)
        form=TransferForm(request.POST if request.method=='POST' else None,site=request.site)
        if request.method=='POST' and form.is_valid():
            d=form.cleaned_data
            if d['moved_on']<timezone.localdate() and not history_unlocked(request): form.add_error('moved_on','Geçmiş işlem kilidini açın.')
            else:
                t=TreasuryTransfer.objects.create(site=request.site,created_by=request.user,creator_name=request.user.get_username(),**d)
                return redirect('treasury_transfer_detail',transfer_id=t.pk)
    return page(request,'form','Virman',form=form,heading='Hesaplar arası virman',note='Virman gelir veya gider değildir. Gerçekleşmiş hareketi kaydedin; eksi bakiyeler hesap ekranında uyarı ile gösterilir.')

@require_safe
def transfer_detail(request,transfer_id):
    t=get_object_or_404(transfers(request.site).select_related('source','target'),pk=transfer_id)
    return page(request,'transfer','Virman detayları',t=t)

@manager_required
@require_http_methods(['GET','POST'])
def transfer_cancel(request,transfer_id):
    with transaction.atomic():
        lock(request); t=get_object_or_404(transfers(request.site),pk=transfer_id)
        if t.cancelled_at: return redirect('treasury_transfer_detail',transfer_id=t.pk)
        if t.moved_on<timezone.localdate() and not history_unlocked(request): raise PermissionDenied('Geçmiş işlem kilidini açın.')
        form=CancelDebtForm(request.POST if request.method=='POST' else None)
        if request.method=='POST' and form.is_valid():
            t.cancelled_at=timezone.now(); t.cancelled_by=request.user; t.canceller_name=request.user.get_username(); t.cancellation_reason=form.cleaned_data['reason']; t.save(update_fields=['cancelled_at','cancelled_by','canceller_name','cancellation_reason'])
            return redirect('treasury_transfer_detail',transfer_id=t.pk)
    return page(request,'form','Virmanı iptal et',form=form,heading='Virmanı iptal et',note='Her iki hesapta ters hareket oluşur. Bankada gerçek para transferi yapılmaz.')

@manager_required
@require_http_methods(['GET','POST'])
def assign(request,kind,record_id):
    if kind not in ('receipt','expense'): raise PermissionDenied()
    if not history_unlocked(request): raise PermissionDenied('Eski ödeme eşleştirmek için Ayarlar > Geçmiş Bilgileri Değiştirme kilidini açın.')
    with transaction.atomic():
        lock(request); qs=receipts(request.site) if kind=='receipt' else disbursements(request.site).filter(expense__cancelled_at__isnull=True)
        p=get_object_or_404(qs,pk=record_id,cancelled_at__isnull=True,treasury_account__isnull=True)
        form=AccountChoice(request.POST if request.method=='POST' else None,site=request.site)
        if request.method=='POST' and form.is_valid():
            a=form.cleaned_data['treasury_account']
            if p.paid_on<a.opening_on: form.add_error('treasury_account','İşlem hesap açılışından önce. Açılış bakiyesine dahil edilmiş olabilir.')
            else:
                p.treasury_account=a; p.treasury_assigned_at=timezone.now(); p.treasury_assigned_by=request.user.get_username(); p.save(update_fields=['treasury_account','treasury_assigned_at','treasury_assigned_by'])
                return redirect('treasury_detail',account_id=a.pk)
    return page(request,'form','Eski ödeme eşleştir',form=form,heading=f'Eski ödeme #{p.pk} · {p.amount} TL',note=f'İşlem tarihi: {p.paid_on:%d.%m.%Y}. Açılış bakiyesinde zaten bulunan işlemi tekrar dahil etmeyin.')
