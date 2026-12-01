from decimal import Decimal
from uuid import uuid4
from django import forms
from django.utils import timezone
from .models import TreasuryAccount

DATE=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'})

class AccountForm(forms.Form):
    name=forms.CharField(label='Hesap adı',max_length=100)
    kind=forms.ChoiceField(label='Hesap türü',choices=TreasuryAccount.Kind.choices)
    bank_name=forms.CharField(label='Banka adı',max_length=100,required=False)
    iban=forms.CharField(label='IBAN (isteğe bağlı)',max_length=34,required=False)
    opening_on=forms.DateField(label='Açılış tarihi',widget=DATE,initial=timezone.localdate)
    opening_balance=forms.DecimalField(label='Gün başı açılış bakiyesi (TL)',max_digits=14,decimal_places=2,localize=True,initial=0)
    def __init__(self,*args,site,**kwargs):
        super().__init__(*args,**kwargs); self.site=site
    def clean(self):
        d=super().clean(); day=d.get('opening_on')
        if day and day>timezone.localdate(): self.add_error('opening_on','Açılış tarihi gelecekte olamaz.')
        if d.get('name') and TreasuryAccount.objects.filter(site=self.site,name__iexact=d['name']).exists(): self.add_error('name','Bu hesap adı zaten kullanılıyor.')
        if d.get('kind')=='cash' and (d.get('bank_name') or d.get('iban')): self.add_error('kind','Nakit kasa için banka bilgisi girilmez.')
        return d

class AccountChoice(forms.Form):
    treasury_account=forms.ModelChoiceField(label='Kasa / banka hesabı',queryset=TreasuryAccount.objects.none(),help_text='Hesabın açılış tarihi işlem tarihinden sonra olamaz.')
    def __init__(self,*args,site,**kwargs):
        super().__init__(*args,**kwargs); self.fields['treasury_account'].queryset=TreasuryAccount.objects.filter(site=site)

class TransferForm(forms.Form):
    token=forms.UUIDField(widget=forms.HiddenInput)
    source=forms.ModelChoiceField(label='Çıkış hesabı',queryset=TreasuryAccount.objects.none())
    target=forms.ModelChoiceField(label='Giriş hesabı',queryset=TreasuryAccount.objects.none())
    amount=forms.DecimalField(label='Virman tutarı (TL)',max_digits=12,decimal_places=2,min_value=Decimal('0.01'),localize=True)
    moved_on=forms.DateField(label='Virman tarihi',widget=DATE,initial=timezone.localdate)
    description=forms.CharField(label='Açıklama',max_length=500)
    def __init__(self,*args,site,**kwargs):
        super().__init__(*args,**kwargs); qs=TreasuryAccount.objects.filter(site=site); self.fields['source'].queryset=qs; self.fields['target'].queryset=qs; self.initial.setdefault('token',uuid4())
    def clean(self):
        d=super().clean(); source=d.get('source'); target=d.get('target'); day=d.get('moved_on')
        if source and source==target: self.add_error('target','Aynı hesaba virman yapılamaz.')
        if day and (day>timezone.localdate() or any(day<a.opening_on for a in (source,target) if a)): self.add_error('moved_on','Tarih hesapların açılışından önce veya gelecekte olamaz.')
        return d
