from decimal import Decimal
from uuid import uuid4
from django import forms
from django.utils import timezone
from .models import Debt, Occupancy


class DebtForm(forms.Form):
    token = forms.UUIDField(widget=forms.HiddenInput)
    target = forms.ChoiceField(label='Borçlandırılacak grup', choices=[('resident','Oturan kişiler (kiracı veya oturan malik)'),('owner','Ev sahipleri (malikler)'),('tenant','Yalnızca kiracılar'),('individual','Tek kişi / daire')])
    individual = forms.ModelChoiceField(label='Kişi ve daire (yalnız tek kişi seçeneğinde)', queryset=Occupancy.objects.none(), required=False)
    category = forms.ChoiceField(label='Borç kalemi', choices=Debt.Category.choices)
    description = forms.CharField(label='Açıklama / dönem', max_length=250, help_text='Örnek: Aralık 2026 aidatı')
    issued_on = forms.DateField(label='Borç tarihi', widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    due_on = forms.DateField(label='Son ödeme tarihi', widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    amount = forms.DecimalField(label='Kişi başına tutar (TL)', min_value=Decimal('0.01'), max_digits=12, decimal_places=2, localize=True)
    discount = forms.DecimalField(label='Kişi başına indirim (TL)', min_value=0, max_digits=12, decimal_places=2, required=False, localize=True)
    discount_reason = forms.CharField(label='İndirim gerekçesi', max_length=250, required=False)

    def __init__(self,*args,site,apartment=None,**kwargs):
        super().__init__(*args,**kwargs)
        qs = Occupancy.objects.filter(apartment__site=site,person__site=site).select_related('person','apartment').order_by('apartment__number','-started_on','pk')
        if apartment:
            qs = qs.filter(apartment=apartment)
            self.fields['target'].choices = [('individual','Tek kişi / daire')]
        self.fields['individual'].queryset = qs
        self.fields['individual'].label_from_instance = lambda o: f'Daire {o.apartment.number} · {o.person.name} ({o.get_role_display()}, {o.started_on:%d.%m.%Y} – {o.ended_on.strftime("%d.%m.%Y") if o.ended_on else "devam"})'
        self.initial.setdefault('token',uuid4())
        self.initial.setdefault('target','individual' if apartment else 'resident')
        self.initial.setdefault('issued_on',timezone.localdate())
        self.initial.setdefault('due_on',timezone.localdate())
        self.initial.setdefault('discount',0)

    def clean(self):
        data=super().clean()
        if self.errors: return data
        data['discount'] = data.get('discount') or 0
        issued = data['issued_on']
        if issued > timezone.localdate(): self.add_error('issued_on','Gelecek tarihli borç oluşturulamaz.')
        if data['due_on'] < issued: self.add_error('due_on','Vade, borç tarihinden önce olamaz.')
        if data['discount'] > data['amount']: self.add_error('discount','İndirim tutarı borcu aşamaz.')
        if data.get('discount') and not data['discount_reason']: self.add_error('discount_reason','İndirim gerekçesi zorunludur.')
        if data['target']=='individual':
            o=data.get('individual')
            if not o: self.add_error('individual','Bir kişi seçin.')
            elif o.started_on > issued or (o.ended_on and o.ended_on < issued): self.add_error('individual','Seçilen kişi borç tarihinde bu daireye bağlı değil.')
        elif data.get('individual'): self.add_error('individual','Toplu işlemde kişi alanını boş bırakın.')
        return data


class CancelDebtForm(forms.Form):
    reason=forms.CharField(label='İptal gerekçesi', max_length=500, widget=forms.Textarea(attrs={'rows':3}))
