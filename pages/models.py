from django.conf import settings
from django.db import models
from django.db.models import Q, F

class Site(models.Model):
    name = models.CharField(max_length=150)
    def __str__(self): return self.name

class Membership(models.Model):
    class Role(models.TextChoices):
        MANAGER = 'manager', 'Yönetici'
        VIEWER = 'viewer', 'Salt okunur'
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name='memberships')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='site_memberships')
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.VIEWER)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['site', 'user'], name='unique_site_user')]

class Apartment(models.Model):
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name='apartments')
    number = models.PositiveIntegerField()
    owner_occupies = models.BooleanField(default=True)
    class Meta:
        ordering = ['number']
        constraints = [models.UniqueConstraint(fields=['site', 'number'], name='unique_site_apartment'), models.CheckConstraint(condition=Q(number__gte=1), name='positive_apartment_number')]

class Person(models.Model):
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name='persons')
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)

class Occupancy(models.Model):
    class Role(models.TextChoices):
        OWNER = 'owner', 'Malik'
        TENANT = 'tenant', 'Kiracı'
    apartment = models.ForeignKey(Apartment, on_delete=models.PROTECT, related_name='occupancies')
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name='occupancies')
    role = models.CharField(max_length=10, choices=Role.choices)
    started_on = models.DateField()
    ended_on = models.DateField(null=True, blank=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=Q(ended_on__isnull=True) | Q(ended_on__gte=F('started_on')), name='valid_occupancy_dates')]
    def clean(self):
        from django.core.exceptions import ValidationError
        if self.apartment_id and self.person_id and self.apartment.site_id != self.person.site_id:
            raise ValidationError('Kişi ve daire aynı apartmana ait olmalıdır.')


class OwnerResidence(models.Model):
    # Malik olma tarihi ile taşınma tarihi birbirinden bağımsızdır.
    ownership = models.ForeignKey(Occupancy, on_delete=models.PROTECT, related_name='residence_periods')
    started_on = models.DateField(null=True, blank=True)  # Eski sürümde bilinmiyordu.
    moved_out_on = models.DateField(null=True, blank=True)  # Çıkış günü hariç.

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(started_on__isnull=True) | Q(moved_out_on__isnull=True) | Q(moved_out_on__gte=F('started_on')), name='valid_owner_residence_dates')]


def document_path(instance, filename):
    from pathlib import Path
    from uuid import uuid4
    return f'{instance.apartment.site_id}/{uuid4().hex}{Path(filename).suffix.lower()}'


class PersonDocument(models.Model):
    apartment = models.ForeignKey(Apartment, on_delete=models.PROTECT, related_name='documents')
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name='documents')
    file = models.FileField(upload_to=document_path)
    original_name = models.CharField(max_length=255)
    description = models.TextField(max_length=2000)
    document_date = models.DateField()
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    uploader_name = models.CharField(max_length=150)

    class Meta:
        ordering = ['-uploaded_at', '-pk']


class HistoryChange(models.Model):
    apartment = models.ForeignKey(Apartment, on_delete=models.PROTECT, related_name='history_changes')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    actor_name = models.CharField(max_length=150)
    changed_at = models.DateTimeField(auto_now_add=True)
    record_type = models.CharField(max_length=30)
    record_id = models.PositiveBigIntegerField()
    before = models.JSONField()
    after = models.JSONField()
    reason = models.CharField(max_length=500)

    class Meta:
        ordering = ['-changed_at', '-pk']


class ResidentListPreference(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    site = models.ForeignKey(Site, on_delete=models.CASCADE)
    column_order = models.JSONField(default=list)
    visible_columns = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'site'], name='unique_resident_list_preference')]
