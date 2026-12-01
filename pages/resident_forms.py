from django import forms
from django.utils import timezone
from .models import Apartment, Person, Occupancy

class ApartmentForm(forms.Form):
    number = forms.IntegerField(label='Daire numarası', min_value=1, max_value=2147483647)

    def __init__(self, *args, site, **kwargs):
        super().__init__(*args, **kwargs)
        self.site = site

    def clean_number(self):
        number = self.cleaned_data['number']
        if Apartment.objects.filter(site=self.site, number=number).exists():
            raise forms.ValidationError('Bu daire numarası zaten kayıtlı.')
        return number

class PersonForm(forms.ModelForm):
    class Meta:
        model = Person
        fields = ['name', 'phone', 'email']
        labels = {'name':'Ad soyad', 'phone':'Telefon', 'email':'E-posta'}

class AssignmentForm(forms.Form):
    role = forms.ChoiceField(label='Kişinin türü', choices=Occupancy.Role.choices)
    existing_person = forms.ModelChoiceField(label='Mevcut kişi', queryset=Person.objects.none(), required=False, empty_label='Yeni kişi oluştur')
    name = forms.CharField(label='Yeni kişinin adı soyadı', max_length=100, required=False)
    phone = forms.CharField(label='Telefon', max_length=40, required=False)
    email = forms.EmailField(label='E-posta', max_length=254, required=False)
    started_on = forms.DateField(label='Başlangıç tarihi', widget=forms.DateInput(attrs={'type':'date'}, format='%Y-%m-%d'), initial=timezone.localdate)

    def __init__(self, *args, site, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['existing_person'].queryset = Person.objects.filter(site=site).order_by('name','pk')
        self.fields['existing_person'].label_from_instance = lambda p: f'{p.name} · #{p.pk}'

    def clean(self):
        data = super().clean()
        if not data.get('existing_person') and not data.get('name'):
            self.add_error('name', 'Mevcut bir kişi seçin veya yeni kişinin adını yazın.')
        if data.get('existing_person') and any(data.get(k) for k in ('name','phone','email')):
            self.add_error('existing_person','Mevcut kişi seçildiğinde yeni kişi alanlarını boş bırakın.')
        if data.get('started_on') and data['started_on'] > timezone.localdate():
            self.add_error('started_on','Gelecekteki atamalar bu sürümde desteklenmiyor.')
        return data

class EndForm(forms.Form):
    ended_on = forms.DateField(label='Son ilişki günü (dahil)', widget=forms.DateInput(attrs={'type':'date'}, format='%Y-%m-%d'))

    def __init__(self, *args, occupancy, **kwargs):
        super().__init__(*args, **kwargs)
        self.occupancy = occupancy

    def clean_ended_on(self):
        day = self.cleaned_data['ended_on']
        if day < self.occupancy.started_on or day > timezone.localdate():
            raise forms.ValidationError('Tarih başlangıç günü ile bugün arasında olmalıdır.')
        return day
