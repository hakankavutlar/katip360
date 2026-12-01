from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='Site',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('name',models.CharField(max_length=150))]),
        migrations.CreateModel(name='Membership',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('role',models.CharField(choices=[('manager','Yönetici'),('viewer','Salt okunur')],default='viewer',max_length=12)),('site',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='memberships',to='pages.site')),('user',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='site_memberships',to=settings.AUTH_USER_MODEL))],options={'constraints':[models.UniqueConstraint(fields=('site','user'),name='unique_site_user')]}),
        migrations.CreateModel(name='Apartment',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('number',models.PositiveIntegerField()),('site',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='apartments',to='pages.site'))],options={'ordering':['number'],'constraints':[models.UniqueConstraint(fields=('site','number'),name='unique_site_apartment'),models.CheckConstraint(condition=models.Q(number__gte=1),name='positive_apartment_number')]}),
        migrations.CreateModel(name='Person',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('name',models.CharField(max_length=100)),('site',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='persons',to='pages.site'))]),
        migrations.CreateModel(name='Occupancy',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('role',models.CharField(choices=[('owner','Malik'),('tenant','Kiracı')],max_length=10)),('started_on',models.DateField()),('ended_on',models.DateField(blank=True,null=True)),('apartment',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='occupancies',to='pages.apartment')),('person',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='occupancies',to='pages.person'))],options={'constraints':[models.CheckConstraint(condition=models.Q(ended_on__isnull=True)|models.Q(ended_on__gte=models.F('started_on')),name='valid_occupancy_dates')]}),
    ]
