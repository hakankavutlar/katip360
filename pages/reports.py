import csv
from decimal import Decimal
from django import forms
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from .models import Site
from .report_service import default_start, financial_report


class ReportForm(forms.Form):
    start = forms.DateField(label='Başlangıç tarihi', widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'),input_formats=['%Y-%m-%d'])
    end = forms.DateField(label='Bitiş tarihi', widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'),input_formats=['%Y-%m-%d'])
    def clean(self):
        data = super().clean()
        start,end = data.get('start'),data.get('end')
        if start and end:
            if start > end:
                raise forms.ValidationError('Başlangıç tarihi bitiş tarihinden sonra olamaz.')
            if end > timezone.localdate():
                raise forms.ValidationError('Bitiş tarihi bugünden sonra olamaz.')
            if (end-start).days > 730:
                raise forms.ValidationError('En fazla 731 günlük rapor seçebilirsiniz.')
        return data


def csv_cell(value):
    if value is None: return ''
    if isinstance(value, Decimal): return format(value,'f').replace('.',',')
    if isinstance(value,str) and (value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n'))):
        return "'"+value
    return value


def export_csv(report, start, end, site_name):
    response=HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition']=f'attachment; filename="rapor_{start}_{end}.csv"'
    response['Cache-Control']='private, no-store'
    response.write('\ufeff')
    writer=csv.writer(response,delimiter=';',lineterminator='\r\n')
    def row(*values): writer.writerow([csv_cell(v) for v in values])
    row('Apartman',site_name); row('Başlangıç',start,'Bitiş',end)
    row('Yöntem','Rapor bitiş tarihi itibarıyla geçerli kayıtlar; iptaller geriye dönük çıkarılır. Virman ve mahsup yeni tahsilat değildir.')
    row('Dönem','Brüt borç (TL)','İndirim (TL)','Net borç (TL)','Dönem borçlarına mahsup (TL)','Tahsilat oranı (%)','Tahsilat (TL)','Fatura (TL)','Gider ödemesi (TL)','Net para hareketi (TL)')
    def monthly(label,r): row(label,r['gross'],r['discount'],r['billed'],r['collected'],r['rate'],r['receipts'],r['expenses'],r['payouts'],r['net'])
    for r in report['rows']: monthly(r['month'].strftime('%Y-%m')+(' (kısmi)' if r['partial'] else ''),r)
    monthly('Toplam',report['total'])
    row(); row('Gider kategorisi','Fatura (TL)','Pay (%)')
    for r in report['expense_categories']: row(r['name'],r['amount'],r['share'])
    row(); row('Borç kategorisi','Net borç (TL)','Pay (%)')
    for r in report['debt_categories']: row(r['name'],r['amount'],r['share'])
    row(); row('Bitiş tarihi itibarıyla (TL)')
    for label,key in [('Kalan alacak','remaining'),('Gecikmiş alacak','overdue'),('Kullanılmamış avans','advance'),('Kalan gider borcu','expense_remaining')]: row(label,report[key])
    row('Dönemde kasa hesabına işlenmemiş tahsilat',report['unassigned_in'])
    row('Dönemde kasa hesabına işlenmemiş gider ödemesi',report['unassigned_out'])
    return response


@require_GET
def index(request):
    today=timezone.localdate()
    form=ReportForm(request.GET if ('start' in request.GET or 'end' in request.GET) else {'start':default_start(today),'end':today})
    report=None
    if form.is_valid():
        start,end=form.cleaned_data['start'],form.cleaned_data['end']
        with transaction.atomic():
            Site.objects.select_for_update().get(pk=request.site.pk)
            report=financial_report(request.site,start,end)
        if request.GET.get('format')=='csv':
            return export_csv(report,start,end,request.site.name)
    elif request.GET.get('format')=='csv':
        return HttpResponse('Geçersiz tarih aralığı.',status=400)
    response=render(request,'pages/reports.html',dict(active='reports',page_title='Raporlar',form=form,report=report))
    response['Cache-Control']='private, no-store'
    return response
