from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.utils import timezone
from .models import Site, Membership, Apartment, Person, Occupancy

class AccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.manager = User.objects.create_user(username='manager',password='Test-pass-1234')
        cls.viewer = User.objects.create_user(username='viewer',password='Test-pass-1234')
        cls.outsider = User.objects.create_user(username='outsider',password='Test-pass-1234')
        cls.a = Site.objects.create(name='Apartman A')
        cls.b = Site.objects.create(name='Apartman B')
        Membership.objects.create(site=cls.a,user=cls.manager,role='manager')
        Membership.objects.create(site=cls.a,user=cls.viewer,role='viewer')
        for site,number,name in [(cls.a,3,'A Sakin'),(cls.b,3,'B Gizli'),(cls.b,9,'B Dokuz')]:
            a = Apartment.objects.create(site=site,number=number)
            p = Person.objects.create(site=site,name=name)
            occupancy = Occupancy.objects.create(apartment=a,person=p,role='tenant',started_on=timezone.localdate())
            if site==cls.a: cls.occupancy=occupancy
            else: cls.foreign_occupancy=occupancy

    def test_login_required_all_pages(self):
        for url in ['/', '/daireler/', '/daireler/3/', '/daireler/3/duzenle/', '/borclar/', '/odemeler/', '/giderler/', '/araclar/', '/raporlar/', '/ayarlar/']:
            self.assertRedirects(self.client.get(url), '/giris/?next='+url,fetch_redirect_response=False)

    def test_login_and_logout(self):
        self.assertEqual(self.client.post('/giris/',{'username':'manager','password':'Test-pass-1234'}).status_code,302)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/cikis/').status_code,405)
        self.assertRedirects(self.client.post('/cikis/'),'/giris/')

    def test_site_isolation(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.get('/daireler/'),'A Sakin')
        self.assertNotContains(self.client.get('/daireler/3/'),'B Gizli')
        self.assertEqual(self.client.get('/daireler/9/').status_code,404)
        self.assertEqual(self.client.post('/apartman-sec/',{'site_id':self.b.pk}).status_code,403)
        self.client.post('/daireler/3/duzenle/',{'occupancy_id':self.foreign_occupancy.pk,'name':'Sızma'})
        self.assertFalse(Person.objects.filter(name='Sızma').exists())

    def test_switch_authorized(self):
        Membership.objects.create(site=self.b,user=self.manager,role='viewer')
        self.client.force_login(self.manager)
        self.assertRedirects(self.client.post('/apartman-sec/',{'site_id':self.b.pk}),'/')
        self.assertContains(self.client.get('/daireler/'),'B Gizli')
        self.assertEqual(self.client.get('/daireler/3/duzenle/').status_code,403)

    def test_manager_edit_persists(self):
        self.client.force_login(self.manager)
        self.assertRedirects(self.client.post('/daireler/3/duzenle/',{'occupancy_id':self.occupancy.pk,'name':'Yeni Ad'}),'/daireler/3/')
        self.assertEqual(Person.objects.get(pk=self.occupancy.person_id).name,'Yeni Ad')
        other = Client(); other.force_login(self.manager)
        self.assertContains(other.get('/daireler/3/'),'Yeni Ad')

    def test_viewer_cannot_write(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get('/daireler/3/').status_code,200)
        self.assertEqual(self.client.get('/daireler/3/duzenle/').status_code,403)
        self.assertEqual(self.client.post('/daireler/3/duzenle/',{'occupancy_id':self.occupancy.pk,'name':'Hata'}).status_code,403)

    def test_no_membership(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get('/').status_code,403)

    def test_csrf(self):
        c=Client(enforce_csrf_checks=True); c.force_login(self.manager)
        self.assertEqual(c.post('/daireler/3/duzenle/',{'occupancy_id':self.occupancy.pk,'name':'Hata'}).status_code,403)

class ResidentManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from datetime import timedelta
        cls.today = timezone.localdate()
        cls.yesterday = cls.today - timedelta(days=1)
        cls.site = Site.objects.create(name='A')
        cls.other = Site.objects.create(name='B')
        cls.manager = get_user_model().objects.create_user(username='m')
        cls.viewer = get_user_model().objects.create_user(username='v')
        Membership.objects.create(site=cls.site,user=cls.manager,role='manager')
        Membership.objects.create(site=cls.site,user=cls.viewer,role='viewer')
        cls.apartment = Apartment.objects.create(site=cls.site,number=1,owner_occupies=False)
        cls.foreign_apartment = Apartment.objects.create(site=cls.other,number=9)
        cls.foreign_person = Person.objects.create(site=cls.other,name='Gizli kişi')
        cls.foreign_occupancy = Occupancy.objects.create(apartment=cls.foreign_apartment,person=cls.foreign_person,role='owner',started_on=cls.yesterday)

    def setUp(self):
        self.client.force_login(self.manager)

    def assignment(self, role='owner', **kwargs):
        data = {'role':role,'name':'Yeni kişi','started_on':str(self.today)}
        data.update(kwargs)
        return self.client.post('/daireler/1/ata/',data)

    def test_create_and_duplicate(self):
        self.assertRedirects(self.client.post('/daireler/yeni/',{'number':2}),'/daireler/2/')
        self.assertFalse(Apartment.objects.get(site=self.site,number=2).owner_occupies)
        self.assertEqual(self.client.post('/daireler/yeni/',{'number':2}).status_code,200)
        self.assertEqual(Apartment.objects.filter(site=self.site,number=2).count(),1)

    def test_owner_tenant_and_list(self):
        self.assertRedirects(self.assignment(name='Malik',phone='123',email='malik@example.com'),'/daireler/1/')
        self.assertContains(self.client.get('/daireler/1/'),'123')
        self.client.post('/daireler/1/oturum/',{'owner_occupies':'1'})
        self.assertEqual(self.client.get('/daireler/').context['rows'][0]['role'],'Ev sahibi')
        self.assertRedirects(self.assignment('tenant',name='Kiracı'),'/daireler/1/')
        row = self.client.get('/daireler/').context['rows'][0]
        self.assertEqual((row['owner_name'],row['name'],row['role']),('Malik','Kiracı','Kiracı'))
        self.assertContains(self.client.get('/daireler/?q=Malik'),'Kiracı')

    def test_overlap_end_and_history(self):
        self.assertEqual(self.assignment('tenant',name='Eski',started_on=str(self.yesterday)).status_code,302)
        old = Occupancy.objects.get(apartment=self.apartment,role='tenant')
        self.assertEqual(self.assignment('tenant',name='Çakışan').status_code,200)
        self.assertFalse(Person.objects.filter(name='Çakışan').exists())
        self.assertRedirects(self.client.post(f'/daireler/1/bitir/{old.pk}/',{'ended_on':str(self.yesterday)}),'/daireler/1/')
        self.assertEqual(self.assignment('tenant',name='Yeni').status_code,302)
        old.refresh_from_db()
        self.assertEqual(old.ended_on,self.yesterday)
        self.assertContains(self.client.get('/daireler/1/'),'Eski')
        self.assertEqual(self.client.get('/daireler/').context['rows'][0]['name'],'Yeni')

    def test_existing_person_multiple_apartments(self):
        person = Person.objects.create(site=self.site,name='Ortak malik')
        self.assertEqual(self.assignment(existing_person=person.pk,name='').status_code,302)
        Apartment.objects.create(site=self.site,number=2)
        self.assertEqual(self.client.post('/daireler/2/ata/',{'role':'owner','existing_person':person.pk,'started_on':str(self.today)}).status_code,302)
        self.assertEqual(person.occupancies.count(),2)

    def test_isolation(self):
        self.assertEqual(self.assignment(existing_person=self.foreign_person.pk,name='').status_code,200)
        self.assertFalse(Occupancy.objects.filter(apartment=self.apartment).exists())
        self.assertEqual(self.client.get('/daireler/9/ata/').status_code,404)
        self.assertEqual(self.client.post(f'/daireler/1/bitir/{self.foreign_occupancy.pk}/',{'ended_on':str(self.today)}).status_code,404)
        self.assertNotContains(self.client.get('/daireler/1/ata/'),'Gizli kişi')

    def test_viewer_and_csrf(self):
        self.client.force_login(self.viewer)
        for url in ['/daireler/yeni/','/daireler/1/ata/','/daireler/1/oturum/','/daireler/1/bitir/1/']:
            self.assertEqual(self.client.post(url,{}).status_code,403)
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.manager)
        self.assertEqual(c.post('/daireler/yeni/',{'number':3}).status_code,403)

    def test_invalid_dates_and_contacts(self):
        from datetime import timedelta
        self.assertEqual(self.assignment(started_on=str(self.today+timedelta(days=1))).status_code,200)
        self.assertEqual(self.assignment(email='invalid').status_code,200)
        self.assertFalse(Occupancy.objects.filter(apartment=self.apartment).exists())
        self.assertEqual(self.assignment(started_on=str(self.today)).status_code,302)
        occ = Occupancy.objects.get(apartment=self.apartment)
        self.assertEqual(self.client.post(f'/daireler/1/bitir/{occ.pk}/',{'ended_on':str(self.yesterday)}).status_code,200)
        occ.refresh_from_db()
        self.assertIsNone(occ.ended_on)
