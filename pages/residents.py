from datetime import timedelta
from django.db import transaction, IntegrityError
from django.db.models import Prefetch, Q
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_http_methods, require_POST
from django.utils import timezone
from .models import Apartment, Occupancy, Person, OwnerResidence
from .residence import active_residences, owner_periods, close_owner_periods, residence_error
from .history_access import history_unlocked
from .access import manager_required
from .resident_columns import preferences, column_specs
from .payment_service import debt_rows, payment_rows, site_payments
from .debt_service import balances, site_debts, money, ZERO
from .resident_forms import ApartmentForm, AssignmentForm, EndForm, PersonForm


def active_people(site):
    today = timezone.localdate()
    return Occupancy.objects.filter(person__site=site, started_on__lte=today).filter(Q(ended_on__isnull=True) | Q(ended_on__gte=today)).select_related('person').prefetch_related(Prefetch('residence_periods', queryset=active_residences(site), to_attr='current_residence')).order_by('-role','pk')


def apartments(request):
    return Apartment.objects.filter(site=request.site).prefetch_related(Prefetch('occupancies', queryset=active_people(request.site), to_attr='current_people'))


def row_for(apartment, balance=None):
    balance = balance or {}
    total, late = balance.get("total", ZERO), balance.get("late", ZERO)
    people = apartment.current_people
    owners = [p for p in people if p.role == Occupancy.Role.OWNER]
    tenants = [p for p in people if p.role == Occupancy.Role.TENANT]
    resident_owners = [p for p in owners if getattr(p, 'current_residence', [])]
    residents = tenants or resident_owners
    def contacts(occupancies, field):
        return ', '.join(dict.fromkeys(getattr(p.person, field) for p in occupancies if getattr(p.person, field))) or '—'

    def dates(values):
        return ', '.join(dict.fromkeys(d.strftime('%d.%m.%Y') if d else 'Bilinmiyor' for d in values)) or '—'

    resident_dates = [p.started_on for p in tenants] if tenants else [r.started_on for p in resident_owners for r in p.current_residence]
    return {'number':apartment.number, 'name':', '.join(p.person.name for p in residents) or '—',
            'owner_name':', '.join(p.person.name for p in owners) or '—',
            'role':'Kiracı' if tenants else ('Ev sahibi' if residents else 'Boş'),
            'debt_text':money(total),'status':'Gecikmiş borç' if late else ('Borç var' if total else 'Borç yok'),'tone':'danger' if late else ('warning' if total else 'success'),'late_text':money(late),'people':people,
            'owner_since':dates(p.started_on for p in owners), 'resident_since':dates(resident_dates),
            'owner_phone':contacts(owners, 'phone'), 'owner_email':contacts(owners, 'email'),
            'resident_phone':contacts(residents, 'phone'), 'resident_email':contacts(residents, 'email'),
            'can_set_occupancy':bool(owners and not tenants), 'owner_occupies':bool(resident_owners)}


def index(request):
    query = request.GET.get('q', '').strip().casefold()
    totals = balances(request.site)
    rows = [row_for(a, totals.get(a.pk)) for a in apartments(request)]
    if query:
        rows = [r for r in rows if query in f"daire {r['number']}" or any(query in p.person.name.casefold() for p in r['people'])]
    order, visible = preferences(request)
    columns = [c for c in column_specs(order, visible) if c['visible']]
    for row in rows:
        row['cells'] = [dict(key=c['key'], value=row[c['key']]) for c in columns]
    return render(request,'pages/residents.html',{'active':'residents','page_title':'Daire Sakinleri','rows':rows,'query':request.GET.get('q',''), 'columns':columns, 'column_count':len(columns)+1})


def detail(request, number):
    apartment = get_object_or_404(apartments(request), number=number)
    history = apartment.occupancies.filter(person__site=request.site).select_related('person').order_by('-started_on','-pk')
    today = timezone.localdate()
    residence_history = [dict(id=o.pk,kind='iliski',name=o.person.name,role='Kiracı',start=o.started_on,end=o.ended_on,active=o.started_on <= today and (not o.ended_on or o.ended_on >= today)) for o in history.filter(role='tenant')]
    active_ids = set(active_residences(request.site).filter(ownership__apartment=apartment).values_list('pk',flat=True))
    residence_history += [dict(id=p.pk,kind='oturum',name=p.ownership.person.name,role='Ev sahibi',start=p.started_on,end=p.moved_out_on,active=p.pk in active_ids) for p in owner_periods(apartment)]
    residence_history.sort(key=lambda r: (r['active'], r['start'] is not None, r['start'] or today, r['id']), reverse=True)
    return render(request,'pages/resident_detail.html',{'active':'residents','page_title':f'Daire {number}','apartment':row_for(apartment, balances(request.site).get(apartment.pk)), 'debts':debt_rows(site_debts(request.site).filter(apartment=apartment).select_related('person','batch')), 'payments':payment_rows(site_payments(request.site).filter(apartment=apartment).select_related('person','apartment')), 'owner_history':history.filter(role='owner'), 'residence_history':residence_history, 'documents':apartment.documents.filter(person__site=request.site).select_related('person'), 'history_unlocked':history_unlocked(request), 'today':today})


def form_page(request, title, form, number=None, note=''):
    return render(request,'pages/resident_form.html',{'active':'residents','page_title':title,'form':form,'number':number,'note':note})


@manager_required
@require_http_methods(['GET','POST'])
def create(request):
    form = ApartmentForm(request.POST if request.method == 'POST' else None, site=request.site)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                apartment = Apartment.objects.create(site=request.site, number=form.cleaned_data['number'], owner_occupies=False)
            return redirect('resident_detail',number=apartment.number)
        except IntegrityError:
            form.add_error('number','Bu daire numarası zaten kayıtlı.')
    return form_page(request,'Yeni daire ekle',form)


@manager_required
@require_http_methods(['GET','POST'])
def assign(request, number):
    apartment = get_object_or_404(apartments(request), number=number)
    form = AssignmentForm(request.POST if request.method == 'POST' else None, site=request.site)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            apartment = get_object_or_404(Apartment.objects.select_for_update(), site=request.site, number=number)
            overlap = apartment.occupancies.filter(role=data['role']).filter(Q(ended_on__isnull=True) | Q(ended_on__gte=data['started_on']))
            if overlap.exists():
                form.add_error('started_on','Bu türde çakışan kayıt var. Önce eski ilişkiyi bitirin; yeni başlangıç, eski son günden sonra olmalıdır.')
            elif data['role'] == 'tenant' and not close_owner_periods(apartment, data['started_on']):
                form.add_error('started_on','Önce çakışan malik oturumunun tarihlerini düzeltin.')
            else:
                person = data['existing_person'] or Person(site=request.site,name=data['name'],phone=data['phone'],email=data['email'])
                if not person.pk:
                    person.full_clean()
                    person.save()
                occupancy = Occupancy(apartment=apartment,person=person,role=data['role'],started_on=data['started_on'])
                occupancy.full_clean()
                occupancy.save()
                # Oturma durumu ayrı bir yönetici kararıdır; yeni atama otomatik olarak malik oturuyor sayılmaz.
                if data['role'] == 'tenant':
                    apartment.owner_occupies = False
                    apartment.save(update_fields=['owner_occupies'])
                return redirect('resident_detail',number=number)
    return form_page(request,f'Daire {number} · Kişi ata',form,number,'Aynı kişiyi başka bir daireye de atayabilirsiniz. Her dairede aynı tarihlerde bir malik ve bir kiracı desteklenir.')


@manager_required
@require_http_methods(['GET','POST'])
def end(request, number, occupancy_id):
    apartment = get_object_or_404(Apartment,site=request.site,number=number)
    occupancy = get_object_or_404(apartment.occupancies.filter(person__site=request.site,ended_on__isnull=True),pk=occupancy_id)
    form = EndForm(request.POST if request.method == 'POST' else None, occupancy=occupancy, initial={'ended_on':timezone.localdate()})
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            apartment = get_object_or_404(Apartment.objects.select_for_update(),site=request.site,number=number)
            occupancy = get_object_or_404(apartment.occupancies.filter(person__site=request.site,ended_on__isnull=True),pk=occupancy_id)
            day = form.cleaned_data['ended_on']
            if occupancy.role == 'owner' and not close_owner_periods(apartment, day + timedelta(days=1), ownership=occupancy):
                form.add_error('ended_on','Oturum başlangıcından önce mülkiyet bitirilemez.')
                return form_page(request, f'Daire {number} · İlişkiyi bitir', form, number)
            occupancy.ended_on = day
            occupancy.full_clean()
            occupancy.save(update_fields=['ended_on'])
        return redirect('resident_detail',number=number)
    return form_page(request,f'Daire {number} · {occupancy.person.name} ilişkisini bitir',form,number,'Kişi ve geçmiş kayıt silinmez. Seçilen tarih son ilişki günüdür; yeni ilişki en erken ertesi gün başlayabilir.')


@manager_required
@require_POST
def occupancy_status(request, number):
    with transaction.atomic():
        apartment = get_object_or_404(Apartment.objects.select_for_update(),site=request.site,number=number)
        current = active_people(request.site).filter(apartment=apartment)
        owner = current.filter(role=Occupancy.Role.OWNER).first()
        if owner and not current.filter(role=Occupancy.Role.TENANT).exists():
            today = timezone.localdate()
            wants_occupy = request.POST.get('owner_occupies') == '1'
            active = active_residences(request.site).filter(ownership=owner).exists()
            if wants_occupy and not active:
                # Normal işlem bugün başlar; eski tarih düzeltmesi özel menüden yapılır.
                error = residence_error(owner, today, None)
                if error:
                    return render(request, 'pages/resident_form.html', {'active':'residents','page_title':'Oturum işlemi','note':error,'number':number,'form':None}, status=400)
                OwnerResidence.objects.create(ownership=owner, started_on=today)
            elif not wants_occupy and active:
                if not close_owner_periods(apartment, today):
                    return render(request, 'pages/resident_form.html', {'active':'residents','page_title':'Oturum işlemi','note':'Bu oturumun kapanış tarihi zaten kayıtlı. Geçmiş düzenleme menüsünden düzeltin.','number':number,'form':None}, status=400)
            apartment.owner_occupies = wants_occupy
            apartment.save(update_fields=['owner_occupies'])
    return redirect('resident_detail',number=number)


@manager_required
@require_http_methods(['GET','POST'])
def edit(request, number):
    apartment = get_object_or_404(apartments(request), number=number)
    row = row_for(apartment)
    people = apartment.current_people
    error = ''
    if request.method == 'POST':
        selected = next((p for p in people if str(p.pk) == request.POST.get('occupancy_id')), None)
        if selected:
            # Eski istemcilerin yalnızca ad göndermesi hâlinde iletişim bilgilerini koru.
            form = PersonForm({'name':request.POST.get('name',''), 'phone':request.POST.get('phone',selected.person.phone),'email':request.POST.get('email',selected.person.email)}, instance=selected.person)
            if form.is_valid():
                form.save()
                return redirect('resident_detail',number=number)
            error = ' '.join(str(e) for errors in form.errors.values() for e in errors)
        else:
            error = 'Geçerli bir sakin seçin.'
    return render(request,'pages/resident_edit.html',{'active':'residents','page_title':f'Daire {number} · Düzenle','apartment':row,'error':error})
