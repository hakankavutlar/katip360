from datetime import timedelta
from django import forms
from django.db import transaction
from django.db.models import Q, F
from django.shortcuts import get_object_or_404, redirect
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .access import manager_required
from .history_access import history_unlocked
from .models import Apartment, Occupancy, OwnerResidence, Person, HistoryChange
from .residence import owner_periods, residence_error
from .residents import form_page


def date_field(label, required=True):
    return forms.DateField(label=label, required=required, widget=forms.DateInput(format='%Y-%m-%d', attrs={'type':'date'}))


class CorrectionForm(forms.Form):
    started_on = date_field('Başlangıç tarihi')
    ended_on = date_field('Son ilişki günü (dahil)', False)
    reason = forms.CharField(label='Değişiklik gerekçesi', max_length=500, widget=forms.Textarea(attrs={'rows':3}))

    def __init__(self, *args, record, site, **kwargs):
        super().__init__(*args, **kwargs)
        self.record = record
        self.is_residence = isinstance(record, OwnerResidence)
        if self.is_residence:
            self.fields['started_on'].required = False
            self.fields['ended_on'].label = 'Çıkış günü (hariç)'
        else:
            self.fields['person'] = forms.ModelChoiceField(label='İlgili kişi', queryset=Person.objects.filter(site=site).order_by('name','pk'))
            self.fields['person'].label_from_instance = lambda p: f'{p.name} · #{p.pk}'
            self.order_fields(['person','started_on','ended_on','reason'])

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        start, end = data['started_on'], data['ended_on']
        rec = self.record
        if self.is_residence:
            error = residence_error(rec.ownership, start, end, exclude=rec.pk)
            if error:
                raise forms.ValidationError(error)
            return data
        today = timezone.localdate()
        if start > today or (end and (end < start or end > today)):
            raise forms.ValidationError('Tarihler geçersiz veya gelecekte.')
        overlaps = rec.apartment.occupancies.filter(role=rec.role).exclude(pk=rec.pk).filter(Q(ended_on__isnull=True) | Q(ended_on__gte=start))
        if end:
            overlaps = overlaps.filter(started_on__lte=end)
        if overlaps.exists():
            raise forms.ValidationError('Aynı türde başka bir ilişkiyle tarihler çakışıyor.')
        if rec.role == 'owner':
            for period in rec.residence_periods.all():
                if (period.started_on is None and start != rec.started_on) or (period.started_on and period.started_on < start) or (period.moved_out_on and period.moved_out_on < start) or (end and (not period.moved_out_on or period.moved_out_on > end + timedelta(days=1))):
                    raise forms.ValidationError('Bağlı malik oturumu bu tarihlerle uyumsuz. Önce oturum tarihlerini düzeltin.')
        else:
            periods = owner_periods(rec.apartment).filter(Q(moved_out_on__isnull=True) | Q(moved_out_on__gt=start))
            if end:
                periods = periods.filter(Q(started_on__lte=end) | Q(started_on__isnull=True, ownership__started_on__lte=end))
            if periods.exclude(started_on__isnull=False, started_on__exact=F('moved_out_on')).exists():
                raise forms.ValidationError('Malik oturumuyla tarihler çakışıyor.')
        return data


def snapshot(record):
    is_residence = isinstance(record, OwnerResidence)
    end = record.moved_out_on if is_residence else record.ended_on
    person = record.ownership.person if is_residence else record.person
    return {'person_id':person.pk, 'person':person.name, 'started_on':str(record.started_on) if record.started_on else None, 'ended_on':str(end) if end else None}


@manager_required
@require_http_methods(['GET','POST'])
def correct(request, number, kind, record_id):
    if not history_unlocked(request):
        raise PermissionDenied('Önce Ayarlar bölümünden geçmiş düzenlemeyi açın.')
    with transaction.atomic():
        apartment = get_object_or_404(Apartment.objects.select_for_update(), site=request.site, number=number)
        if kind == 'oturum':
            record = get_object_or_404(owner_periods(apartment), pk=record_id)
            initial = {'started_on':record.started_on,'ended_on':record.moved_out_on}
        elif kind == 'iliski':
            record = get_object_or_404(apartment.occupancies.filter(person__site=request.site), pk=record_id)
            initial = {'started_on':record.started_on,'ended_on':record.ended_on,'person':record.person_id}
        else:
            from django.http import Http404
            raise Http404
        form = CorrectionForm(request.POST if request.method == 'POST' else None, record=record, site=request.site, initial=initial)
        if request.method == 'POST' and form.is_valid():
            before = snapshot(record)
            record.started_on = form.cleaned_data['started_on']
            if kind == 'oturum':
                record.moved_out_on = form.cleaned_data['ended_on']
            else:
                record.ended_on = form.cleaned_data['ended_on']
                record.person = form.cleaned_data['person']
            record.full_clean()
            record.save()
            after = snapshot(record)
            if before != after:
                HistoryChange.objects.create(apartment=apartment, actor=request.user, actor_name=request.user.get_username(), record_type=kind, record_id=record.pk, before=before, after=after, reason=form.cleaned_data['reason'])
            return redirect('resident_detail', number=number)
    return form_page(request, f'Daire {number} · Geçmiş kaydı düzelt', form, number, 'Değişiklik öncesi ve sonrası, kullanıcı, zaman ve gerekçe kaydedilir.')
