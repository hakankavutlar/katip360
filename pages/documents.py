from pathlib import Path
from django import forms
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.http import require_http_methods, require_safe
from django.utils import timezone
from .access import manager_required
from .models import Apartment, Person, PersonDocument


class DocumentForm(forms.Form):
    person = forms.ModelChoiceField(label='Belgenin ait olduğu kişi', queryset=Person.objects.none())
    file = forms.FileField(label='Belge dosyası', help_text='PDF, JPG, JPEG veya PNG · En fazla 20 MB')
    description = forms.CharField(label='Açıklama', max_length=2000, widget=forms.Textarea(attrs={'rows':4}))
    document_date = forms.DateField(label='Belgenin kendi tarihi', initial=timezone.localdate, widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))

    def __init__(self, *args, apartment, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['person'].queryset = Person.objects.filter(site=apartment.site, occupancies__apartment=apartment).distinct().order_by('name','pk')
        self.fields['person'].label_from_instance = lambda p: f'{p.name} · #{p.pk}'
        self.fields['file'].widget.attrs['accept'] = '.pdf,.jpg,.jpeg,.png'

    def clean_file(self):
        f = self.cleaned_data['file']
        if f.size > 20 * 1024 * 1024:
            raise forms.ValidationError('Dosya 20 MB sınırını aşıyor.')
        suffix = Path(f.name).suffix.lower()
        signatures = {'.pdf':b'%PDF-', '.jpg':b'\xff\xd8\xff', '.jpeg':b'\xff\xd8\xff', '.png':b'\x89PNG\r\n\x1a\n'}
        head = f.read(8)
        f.seek(0)
        if suffix not in signatures or not head.startswith(signatures[suffix]):
            raise forms.ValidationError('Geçerli bir PDF, JPEG veya PNG dosyası seçin.')
        return f


@manager_required
@require_http_methods(['GET','POST'])
def add(request, number):
    apartment = get_object_or_404(Apartment, site=request.site, number=number)
    form = DocumentForm(request.POST if request.method == 'POST' else None, request.FILES if request.method == 'POST' else None, apartment=apartment)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        PersonDocument.objects.create(apartment=apartment, person=data['person'], file=data['file'], original_name=data['file'].name, description=data['description'], document_date=data['document_date'], uploaded_by=request.user, uploader_name=request.user.get_username())
        return redirect('resident_detail', number=number)
    return render(request,'pages/document_form.html',{'active':'residents','page_title':f'Daire {number} · Belge ekle','number':number,'form':form})


@require_safe
def download(request, number, document_id):
    doc = get_object_or_404(PersonDocument, pk=document_id, apartment__site=request.site, apartment__number=number, person__site=request.site)
    try:
        file = doc.file.open('rb')
    except OSError:
        raise Http404('Belge dosyası bulunamadı.')
    response = FileResponse(file, as_attachment=True, filename=doc.original_name, content_type='application/octet-stream')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response
