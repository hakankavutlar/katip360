from getpass import getpass
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from pages.models import Site, Membership, Apartment, Person, Occupancy, OwnerResidence

class Command(BaseCommand):
    help = 'Yerel yönetici ve apartman oluşturur; isteğe bağlı temsili sakinler ekler.'
    def handle(self,*args,**options):
        User = get_user_model()
        if Membership.objects.exists():
            raise CommandError('İlk kurulum zaten yapılmış. Yeni üyelik için yetki_ekle komutunu kullanın.')
        name = input('Apartman adi [Ornek Apartmani]: ').strip() or 'Örnek Apartmanı'
        username = input('Yonetici kullanici adi: ').strip()
        if not username or User.objects.filter(username=username).exists() or len(name)>150:
            raise CommandError('Geçersiz veya mevcut kullanıcı adı / apartman adı.')
        user = User(username=username)
        try:
            user.full_clean(exclude=['password'])
            password = getpass('Yonetici parolasi: ')
            if password != getpass('Parola tekrar: '):
                raise CommandError('Parolalar eşleşmedi.')
            validate_password(password,user=user)
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages))
        demo = input('8 ornek daire ve sakin eklensin mi? [e/H]: ').strip().lower() == 'e'
        with transaction.atomic():
            user.set_password(password)
            user.save()
            site = Site.objects.create(name=name)
            Membership.objects.create(site=site,user=user,role=Membership.Role.MANAGER)
            if demo:
                for n, person_name, role in [(1,'Deniz Kaya','owner'),(2,'Ece Yılmaz','tenant'),(3,'Mert Demir','tenant'),(4,'Selin Aydın','owner'),(5,'Can Akın','tenant'),(6,'Elif Çelik','owner'),(7,'Emre Arslan','tenant'),(8,'Derya Koç','owner')]:
                    a = Apartment.objects.create(site=site,number=n)
                    p = Person.objects.create(site=site,name=person_name)
                    occupancy = Occupancy.objects.create(apartment=a,person=p,role=role,started_on=timezone.localdate())
                    if role == "owner":
                        OwnerResidence.objects.create(ownership=occupancy, started_on=timezone.localdate())
        self.stdout.write(self.style.SUCCESS(f'Kurulum tamamlandı. Apartman ID: {site.pk}'))
