from uuid import UUID
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.core.exceptions import PermissionDenied
from django.views.decorators.http import require_http_methods, require_safe
from django.utils import timezone
from .access import manager_required
from .history_access import history_unlocked
from .models import Site, Expense, ExpensePayment, ExpenseCategory, ExpenseDocument
from .expense_service import expense_rows, totals, categories
from .expense_forms import ExpenseForm, ExpensePaymentForm, CategoryForm, ExpenseDocumentForm
from .debt_forms import CancelDebtForm


def page(request, template, title, **context):
    return render(request,'pages/'+template+'.html',dict(active='expenses',page_title=title,**context))


def token(request):
    try: return UUID(request.POST.get('token',''))
    except (TypeError,ValueError): return None


def lock(request):
    Site.objects.select_for_update().get(pk=request.site.pk)


def history_guard(request, day):
    if day<timezone.localdate() and not history_unlocked(request): raise PermissionDenied('Geçmiş işlem kilidini Ayarlar bölümünden açın.')


@require_safe
def index(request):
    qs=expense_rows(request.site); q=request.GET.get('q','').strip(); category=request.GET.get('kategori',''); status=request.GET.get('durum','')
    if q: qs=qs.filter(Q(supplier__icontains=q)|Q(description__icontains=q)|Q(invoice_number__icontains=q))
    if category: qs=qs.filter(category=category)
    if status=='cancelled': qs=qs.filter(cancelled_at__isnull=False)
    elif status in ('open','paid','late'):
        qs=qs.filter(cancelled_at__isnull=True)
        qs=qs.filter(remaining=0) if status=='paid' else qs.filter(remaining__gt=0)
        if status=='late': qs=qs.filter(due_on__lt=timezone.localdate())
    rows=list(qs); return page(request,'expenses','Giderler',expenses=rows,q=q,category=category,status=status,categories=categories(request.site),today=timezone.localdate(),**totals(rows))


@manager_required
@require_http_methods(['GET','POST'])
def create(request):
    form=ExpenseForm(request.POST if request.method=='POST' else None,site=request.site)
    if request.method=='POST':
        with transaction.atomic():
            lock(request)
            existing=Expense.objects.filter(site=request.site,token=token(request)).first() if token(request) else None
            if existing: return redirect('expense_detail',expense_id=existing.pk)
            if form.is_valid():
                d=form.cleaned_data
                if d['issued_on']<timezone.localdate() and not history_unlocked(request): form.add_error('issued_on','Geçmiş işlem kilidini Ayarlar bölümünden açın.')
                else:
                    e=Expense.objects.create(site=request.site,created_by=request.user,creator_name=request.user.get_username(),**d)
                    return redirect('expense_detail',expense_id=e.pk)
    return page(request,'expense_form','Yeni gider',form=form,heading='Yeni gider',submit='Gideri kaydet')


@require_safe
def detail(request,expense_id):
    e=get_object_or_404(expense_rows(request.site),pk=expense_id)
    return page(request,'expense_detail',f'Gider #{e.pk}',expense=e,today=timezone.localdate(),payments=e.payments.all(),documents=e.documents.all())


@manager_required
@require_http_methods(['GET','POST'])
def pay(request,expense_id):
    with transaction.atomic():
        lock(request); e=get_object_or_404(expense_rows(request.site),pk=expense_id)
        if request.method=='POST' and token(request) and e.payments.filter(token=token(request)).exists(): return redirect('expense_detail',expense_id=e.pk)
        if e.cancelled_at or e.remaining<=0: return redirect('expense_detail',expense_id=e.pk)
        form=ExpensePaymentForm(request.POST if request.method=='POST' else None,expense=e)
        if request.method=='POST' and form.is_valid():
            d=form.cleaned_data
            if d['paid_on']<timezone.localdate() and not history_unlocked(request): form.add_error('paid_on','Geçmiş işlem kilidini Ayarlar bölümünden açın.')
            elif d['paid_on']<d['treasury_account'].opening_on: form.add_error('treasury_account','Ödeme hesap açılışından önce olamaz.')
            else:
                ExpensePayment.objects.create(expense=e,created_by=request.user,creator_name=request.user.get_username(),**d)
                return redirect('expense_detail',expense_id=e.pk)
    return page(request,'expense_form','Gider ödemesi',form=form,expense=e,heading='Gider ödemesi',submit='Ödemeyi kaydet')


@manager_required
@require_http_methods(['GET','POST'])
def cancel(request,expense_id,payment_id=None):
    with transaction.atomic():
        lock(request); e=get_object_or_404(expense_rows(request.site),pk=expense_id)
        obj=get_object_or_404(e.payments,pk=payment_id) if payment_id is not None else e
        if obj.cancelled_at: return redirect('expense_detail',expense_id=e.pk)
        history_guard(request,obj.paid_on if payment_id is not None else e.issued_on)
        form=CancelDebtForm(request.POST if request.method=='POST' else None)
        if request.method=='POST' and form.is_valid():
            if payment_id is None and e.paid_amount>0: form.add_error(None,'Önce aktif gider ödemelerini iptal edin.')
            else:
                obj.cancelled_at=timezone.now(); obj.cancelled_by=request.user; obj.canceller_name=request.user.get_username(); obj.cancellation_reason=form.cleaned_data['reason']; obj.save(update_fields=['cancelled_at','cancelled_by','canceller_name','cancellation_reason'])
                return redirect('expense_detail',expense_id=e.pk)
    return page(request,'expense_form','İptal işlemi',form=form,expense=e,heading='Gider ödemesini iptal et' if payment_id is not None else 'Gideri iptal et',submit='İptali onayla',cancel_warning=True)


@manager_required
@require_http_methods(['GET','POST'])
def category_add(request):
    form=CategoryForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            lock(request); name=form.cleaned_data['name']
            if any(c.casefold()==name.casefold() for c in categories(request.site)): form.add_error('name','Bu kategori zaten var.')
            else: ExpenseCategory.objects.create(site=request.site,name=name); return redirect('expense_categories')
    return page(request,'expense_categories','Gider kategorileri',form=form,categories=categories(request.site))


@manager_required
@require_http_methods(['GET','POST'])
def document_add(request,expense_id):
    e=get_object_or_404(Expense,site=request.site,pk=expense_id)
    form=ExpenseDocumentForm(request.POST if request.method=='POST' else None,request.FILES if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        d=form.cleaned_data; ExpenseDocument.objects.create(expense=e,original_name=d['file'].name,uploaded_by=request.user,uploader_name=request.user.get_username(),**d)
        return redirect('expense_detail',expense_id=e.pk)
    return page(request,'expense_form','Gider belgesi ekle',form=form,expense=e,heading='Gider belgesi ekle',submit='Belgeyi kaydet')


@require_safe
def document_download(request,expense_id,document_id):
    doc=get_object_or_404(ExpenseDocument,pk=document_id,expense_id=expense_id,expense__site=request.site)
    try: file=doc.file.open('rb')
    except OSError: raise Http404('Belge dosyası bulunamadı.')
    response=FileResponse(file,as_attachment=True,filename=doc.original_name,content_type='application/octet-stream'); response['X-Content-Type-Options']='nosniff'; response['Cache-Control']='private, no-store'; return response
