from decimal import Decimal
from uuid import uuid4
from django import forms
from django.utils import timezone
from .models import Payment, TreasuryAccount


class PaymentForm(forms.Form):
    token=forms.UUIDField(widget=forms.HiddenInput)
    amount=forms.DecimalField(label='Tahsil edilen tutar (TL)', max_digits=12, decimal_places=2, min_value=Decimal('0.01'), localize=True)
    paid_on=forms.DateField(label='Ödeme tarihi',widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    treasury_account=forms.ModelChoiceField(label="Tahsilat hesabı",queryset=TreasuryAccount.objects.none(),help_text="Önce Kasa ve Banka sayfasında hesap oluşturun.")
    method=forms.ChoiceField(label='Ödeme yöntemi',choices=Payment.Method.choices)
    reference=forms.CharField(label='Dekont / referans numarası',max_length=100,required=False)
    description=forms.CharField(label='Açıklama',max_length=500,required=False,widget=forms.Textarea(attrs={'rows':3}))
    debts=forms.MultipleChoiceField(label='Kapatılacak borçlar',required=False,widget=forms.CheckboxSelectMultiple)

    def __init__(self,*args,debts,site,selected=None,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['treasury_account'].queryset=TreasuryAccount.objects.filter(site=site)
        self.fields['debts'].choices=debt_choices(debts)
        self.initial.setdefault('token',uuid4())
        self.initial.setdefault('paid_on',timezone.localdate())
        self.initial.setdefault('debts',selected if selected is not None else [str(d.pk) for d in debts])

    def clean_paid_on(self):
        day=self.cleaned_data['paid_on']
        if day>timezone.localdate(): raise forms.ValidationError('Gelecek tarihli ödeme kaydedilemez.')
        return day


def debt_choices(debts):
    from .debt_service import money
    return [(str(d.pk),f'{d.get_category_display()} · {d.description} · vade {d.due_on:%d.%m.%Y} · kalan {money(d.remaining)}') for d in debts]


class CreditForm(forms.Form):
    debts=forms.MultipleChoiceField(label='Kapatılacak borçlar',widget=forms.CheckboxSelectMultiple)
    def __init__(self,*args,debts,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['debts'].choices=debt_choices(debts)
