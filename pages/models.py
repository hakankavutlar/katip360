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


class DebtBatch(models.Model):
    token = models.UUIDField(editable=False)
    site = models.ForeignKey(Site, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    creator_name = models.CharField(max_length=150)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["site", "token"], name="unique_site_debt_token")]


class Debt(models.Model):
    class Category(models.TextChoices):
        DUES = 'dues', 'Aidat'
        FIXTURE = 'fixture', 'Demirbaş'
        ELECTRIC = 'electric', 'Elektrik'
        WATER = 'water', 'Su'
        GAS = 'gas', 'Doğalgaz'
        FUEL = 'fuel', 'Yakıt'
        OTHER = 'other', 'Diğer'
    batch = models.ForeignKey(DebtBatch, on_delete=models.PROTECT, related_name='debts')
    apartment = models.ForeignKey(Apartment, on_delete=models.PROTECT, related_name='debts')
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name='debts')
    person_name = models.CharField(max_length=100)
    role = models.CharField(max_length=10, choices=Occupancy.Role.choices)
    category = models.CharField(max_length=12, choices=Category.choices)
    description = models.CharField(max_length=250)
    issued_on = models.DateField()
    due_on = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_reason = models.CharField(max_length=250, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='cancelled_debts')
    canceller_name = models.CharField(max_length=150, blank=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)

    @property
    def net_amount(self):
        return self.amount - self.discount

    class Meta:
        ordering = ['-issued_on', '-pk']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='debt_positive_amount'),
            models.CheckConstraint(condition=Q(discount__gte=0, discount__lte=F('amount')), name='debt_valid_discount'),
            models.CheckConstraint(condition=Q(due_on__gte=F('issued_on')), name='debt_valid_dates'),
            models.UniqueConstraint(fields=['batch','apartment'], name='debt_one_per_batch_apartment'),
        ]
        indexes = [models.Index(fields=['apartment','cancelled_at','due_on'], name='debt_apt_status_due_idx')]


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = 'cash', 'Nakit'
        TRANSFER = 'transfer', 'Havale / EFT / FAST'
        CARD = 'card', 'Kart'
        OTHER = 'other', 'Diğer'
    token = models.UUIDField(editable=False)
    apartment = models.ForeignKey(Apartment, on_delete=models.PROTECT, related_name='payments')
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name='payments')
    person_name = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_on = models.DateField()
    method = models.CharField(max_length=12, choices=Method.choices)
    reference = models.CharField(max_length=100, blank=True)
    description = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='created_payments')
    creator_name = models.CharField(max_length=150)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='cancelled_payments')
    canceller_name = models.CharField(max_length=150, blank=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ['-paid_on', '-pk']
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name='payment_positive_amount'), models.UniqueConstraint(fields=['apartment','token'], name='unique_apartment_payment_token')]
        indexes = [models.Index(fields=['apartment','person','cancelled_at'], name='payment_account_status_idx')]


class PaymentAllocation(models.Model):
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name='allocations')
    debt = models.ForeignKey(Debt, on_delete=models.PROTECT, related_name='allocations')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    applied_on = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    creator_name = models.CharField(max_length=150)

    class Meta:
        ordering = ['pk']
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name='allocation_positive_amount')]
