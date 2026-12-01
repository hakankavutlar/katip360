from decimal import Decimal
from uuid import uuid4
from django import forms
from django.utils import timezone
from .models import Payment, TreasuryAccount
from .expense_service import categories
from .documents import DocumentForm

DATE = {'type':'date'}

class ExpenseForm(forms.Form):
    token=forms.UUIDField(widget=forms.HiddenInput)
    category=forms.ChoiceField(label='Gider kategorisi')
    supplier=forms.CharField(label='Tedarikçi / alacaklı',max_length=150)
    description=forms.CharField(label='Açıklama',max_length=500,widget=forms.Textarea(attrs={'rows':3}))
    invoice_number=forms.CharField(label='Fatura / belge numarası',max_length=100,required=False)
    issued_on=forms.DateField(label='Gider / fatura tarihi',widget=forms.DateInput(format='%Y-%m-%d',attrs=DATE))
    due_on=forms.DateField(label='Son ödeme tarihi',widget=forms.DateInput(format='%Y-%m-%d',attrs=DATE))
    amount=forms.DecimalField(label='Toplam tutar (TL)',max_digits=12,decimal_places=2,min_value=Decimal('0.01'),localize=True)
    def __init__(self,*args,site,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['category'].choices=[(c,c) for c in categories(site)]
        self.initial.update(token=uuid4(),issued_on=timezone.localdate(),due_on=timezone.localdate())
    def clean(self):
        d=super().clean(); issued=d.get('issued_on'); due=d.get('due_on')
        if issued and issued>timezone.localdate(): self.add_error('issued_on','Gelecek tarihli gider kaydedilemez.')
        if issued and due and due<issued: self.add_error('due_on','Vade gider tarihinden önce olamaz.')
        return d

class ExpensePaymentForm(forms.Form):
    token=forms.UUIDField(widget=forms.HiddenInput)
    amount=forms.DecimalField(label='Ödenen tutar (TL)',max_digits=12,decimal_places=2,min_value=Decimal('0.01'),localize=True)
    paid_on=forms.DateField(label='Ödeme tarihi',widget=forms.DateInput(format='%Y-%m-%d',attrs=DATE))
    treasury_account=forms.ModelChoiceField(label="Ödeme hesabı",queryset=TreasuryAccount.objects.none(),help_text="Önce Kasa ve Banka sayfasında hesap oluşturun.")
    method=forms.ChoiceField(label='Ödeme yöntemi',choices=Payment.Method.choices)
    reference=forms.CharField(label='Dekont / referans numarası',max_length=100,required=False)
    def __init__(self,*args,expense,**kwargs):
        super().__init__(*args,**kwargs); self.expense=expense
        self.fields["treasury_account"].queryset=TreasuryAccount.objects.filter(site=expense.site)
        self.initial.update(token=uuid4(),paid_on=timezone.localdate(),amount=expense.remaining)
    def clean_amount(self):
        a=self.cleaned_data['amount']
        if a>self.expense.remaining: raise forms.ValidationError('Ödeme kalan gider borcunu aşamaz.')
        return a
    def clean_paid_on(self):
        day=self.cleaned_data['paid_on']
        if not self.expense.issued_on<=day<=timezone.localdate(): raise forms.ValidationError('Ödeme tarihi gider tarihi ile bugün arasında olmalıdır.')
        return day

class CategoryForm(forms.Form):
    name=forms.CharField(label='Yeni kategori adı',max_length=80)

class ExpenseDocumentForm(forms.Form):
    file=forms.FileField(label='Belge dosyası',help_text='PDF, JPEG, PNG · En fazla 20 MB',widget=forms.ClearableFileInput(attrs={'accept':'.pdf,.jpg,.jpeg,.png'}))
    description=forms.CharField(label='Belge açıklaması',max_length=500,widget=forms.Textarea(attrs={'rows':3}))
    document_date=forms.DateField(label='Belgenin tarihi',initial=timezone.localdate,widget=forms.DateInput(format='%Y-%m-%d',attrs=DATE))
    clean_file=DocumentForm.clean_file
