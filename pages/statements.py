from django import forms
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET
from .models import Site, Apartment, Person
from .payment_service import accounts
from .statement_service import statement


class DateRangeForm(forms.Form):
    start = forms.DateField(required=False, label='Başlangıç tarihi', widget=forms.DateInput(attrs={'type':'date'}, format='%Y-%m-%d'), input_formats=['%Y-%m-%d'])
    end = forms.DateField(required=False, label='Bitiş tarihi', widget=forms.DateInput(attrs={'type':'date'}, format='%Y-%m-%d'), input_formats=['%Y-%m-%d'])

    def clean(self):
        data = super().clean()
        if data.get('start') and data.get('end') and data['start'] > data['end']:
            raise forms.ValidationError('Başlangıç tarihi bitiş tarihinden sonra olamaz.')
        return data


@require_GET
def index(request, number=None):
    apartment = get_object_or_404(Apartment, site=request.site, number=number) if number is not None else None
    query = request.GET.get('q', '').strip()[:100]
    pairs = accounts(request.site, apartment)
    if query:
        pairs = [(a,p) for a,p in pairs if query.casefold() in p.name.casefold() or query == str(a.number)]
    return render(request, 'pages/statement_choose.html', dict(active='statements', page_title='Hesap ekstreleri', apartment=apartment, accounts=pairs, query=query))


@require_GET
def detail(request, number, person_id):
    form = DateRangeForm(request.GET)
    with transaction.atomic():
        # V0.5/V0.6 finansal yazmaları da aynı site satırını kilitler.
        Site.objects.select_for_update().get(pk=request.site.pk)
        apartment = get_object_or_404(Apartment, site=request.site, number=number)
        person = get_object_or_404(Person, site=request.site, pk=person_id)
        if not any(p.pk == person.pk for _,p in accounts(request.site, apartment)):
            from django.http import Http404
            raise Http404('Bu daireye ait hesap bulunamadı.')
        result = statement(request.site, apartment, person, **form.cleaned_data) if form.is_valid() else None
    return render(request, 'pages/statement_detail.html', dict(active='statements', page_title='Kişi hesap ekstresi', apartment=apartment, person=person, form=form, statement=result))
