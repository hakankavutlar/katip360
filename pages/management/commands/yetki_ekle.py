from getpass import getpass
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from pages.models import Site, Membership

class Command(BaseCommand):
    help = 'Yerel terminalden mevcut apartmana kullanıcı yetkisi verir.'
    def add_arguments(self, parser):
        parser.add_argument('site_id', type=int)
        parser.add_argument('username')
        parser.add_argument('role', choices=['manager','viewer'])
    @transaction.atomic
    def handle(self,*args,**opts):
        User = get_user_model()
        site = Site.objects.filter(pk=opts['site_id']).first()
        if not site: raise CommandError('Apartman bulunamadı.')
        user = User.objects.filter(username=opts['username']).first()
        if not user:
            user = User(username=opts['username'])
            try:
                user.full_clean(exclude=['password'])
                password = getpass('Yeni kullanici parolasi: ')
                if password != getpass('Parola tekrar: '): raise CommandError('Parolalar eşleşmedi.')
                validate_password(password,user=user)
            except ValidationError as exc:
                raise CommandError('; '.join(exc.messages))
            user.set_password(password)
            user.save()
        Membership.objects.update_or_create(site=site,user=user,defaults={'role':opts['role']})
        self.stdout.write(self.style.SUCCESS('Yetki kaydedildi.'))
