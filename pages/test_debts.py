from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from .models import Site, Membership, Apartment, Person, Occupancy, OwnerResidence, Debt, DebtBatch
from .debt_service import balances


@override_settings(HISTORY_EDIT_PIN='1234')
class DebtTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today=timezone.localdate(); day=cls.today-timedelta(days=30)
        cls.site=Site.objects.create(name='A'); cls.other=Site.objects.create(name='B')
        cls.manager=get_user_model().objects.create_user(username='manager-debt')
        cls.viewer=get_user_model().objects.create_user(username='viewer-debt')
        Membership.objects.create(user=cls.manager,site=cls.site,role='manager')
        Membership.objects.create(user=cls.viewer,site=cls.site,role='viewer')
        cls.a=Apartment.objects.create(site=cls.site,number=1)
        cls.b=Apartment.objects.create(site=cls.site,number=2)
        cls.c=Apartment.objects.create(site=cls.site,number=3)
        cls.d=Apartment.objects.create(site=cls.other,number=4)
        def relation(apt,name,role):
            return Occupancy.objects.create(apartment=apt,person=Person.objects.create(site=apt.site,name=name),role=role,started_on=day)
        cls.owner=relation(cls.a,'Ev sahibi','owner'); cls.tenant=relation(cls.a,'Kiracı','tenant')
        cls.resident=relation(cls.b,'Oturan malik','owner'); OwnerResidence.objects.create(ownership=cls.resident,started_on=day)
        cls.empty=relation(cls.c,'Boş malik','owner'); cls.foreign=relation(cls.d,'Yabancı','owner')

    def setUp(self): self.client.force_login(self.manager)

    def data(self,**kw):
        return dict(token=str(uuid4()),target='resident',individual='',category='dues',description='Aralık aidatı',issued_on=str(self.today),due_on=str(self.today),amount='1000,50',discount='50,25',discount_reason='İndirim',**{})|kw

    def preview(self,data,url='/borclar/yeni/'):
        r=self.client.post(url,data); self.assertEqual(r.status_code,200); self.assertIsNotNone(r.context['preview'],r.context['form'].errors); return r.context['preview']

    def commit(self,data,url='/borclar/yeni/'):
        p=self.preview(data,url); r=self.client.post(url,data|dict(confirm='1',preview_token=p['token'])); self.assertEqual(r.status_code,302); return p

    def test_bulk_residents_preview_and_idempotency(self):
        data=self.data(); p=self.preview(data); self.assertEqual([o.pk for o in p['targets']],[self.tenant.pk,self.resident.pk]); self.assertEqual(p['skipped'],[3]); self.assertEqual(Debt.objects.count(),0)
        for _ in range(2): self.assertEqual(self.client.post('/borclar/yeni/',data|dict(confirm='1',preview_token=p['token'])).status_code,302)
        self.assertEqual(Debt.objects.count(),2); self.assertEqual(DebtBatch.objects.count(),1); self.assertEqual(Debt.objects.first().net_amount,Decimal('950.25'))
        self.assertEqual(balances(self.site)[self.a.pk]['total'],Decimal('950.25'))
        self.assertContains(self.client.get('/daireler/1/'),'Aralık aidatı'); self.assertContains(self.client.get('/borclar/'),'950,25'); self.assertContains(self.client.get('/'),'1.900,50')

    def test_bulk_owner_and_tenant(self):
        self.commit(self.data(target='owner',category='fixture')); self.assertSetEqual(set(Debt.objects.values_list('person_id',flat=True)),{self.owner.person_id,self.resident.person_id,self.empty.person_id})
        self.commit(self.data(target='tenant')); self.assertEqual(Debt.objects.count(),4); self.assertFalse(Debt.objects.filter(person=self.foreign.person).exists())

    def test_individual_and_scope(self):
        url='/daireler/1/borc-ekle/'
        self.commit(self.data(target='individual',individual=self.owner.pk),url); self.assertEqual(Debt.objects.get().person_id,self.owner.person_id)
        for rel in (self.empty,self.foreign):
            r=self.client.post(url,self.data(target='individual',individual=rel.pk)); self.assertTrue(r.context['form'].errors)
        self.assertEqual(self.client.get('/daireler/4/borc-ekle/').status_code,404)

    def test_validation_and_tamper(self):
        for extra in (dict(amount='0'),dict(discount='1001'),dict(discount_reason=''),dict(due_on=str(self.today-timedelta(days=1))),dict(issued_on=str(self.today+timedelta(days=1))),dict(target='individual',individual='')):
            r=self.client.post('/borclar/yeni/',self.data(**extra)); self.assertTrue(r.context['form'].errors)
        data=self.data(); p=self.preview(data); r=self.client.post('/borclar/yeni/',data|dict(amount='2000',confirm='1',preview_token=p['token'])); self.assertTrue(r.context['form'].errors); self.assertFalse(Debt.objects.exists())

    def test_backdated_pin_and_cancellation(self):
        day=self.today-timedelta(days=2); data=self.data(issued_on=str(day),due_on=str(day))
        r=self.client.post('/borclar/yeni/',data); self.assertTrue(r.context['form'].errors)
        self.client.post('/ayarlar/gecmis/',{'pin':'1234'}); self.commit(data)
        d=Debt.objects.get(apartment=self.a); self.assertEqual(balances(self.site)[self.a.pk]['late'],Decimal('950.25')); self.assertContains(self.client.get('/daireler/'),'Gecikmiş'); self.assertContains(self.client.get('/borclar/?durum=late'),'Aralık aidatı')
        self.client.post('/ayarlar/gecmis/',{'action':'lock'}); self.assertEqual(self.client.post(f'/borclar/{d.pk}/iptal/',{'reason':'Hata'}).status_code,403)
        self.client.post('/ayarlar/gecmis/',{'pin':'1234'}); self.assertEqual(self.client.post(f'/borclar/{d.pk}/iptal/',{'reason':'Hata'}).status_code,302); d.refresh_from_db(); self.assertEqual(d.cancellation_reason,'Hata'); self.assertEqual(d.cancelled_by,self.manager); self.assertNotIn(self.a.pk,balances(self.site))

    def test_full_discount_no_overdue_and_person_stable(self):
        self.client.post('/ayarlar/gecmis/',{'pin':'1234'}); day=self.today-timedelta(days=1)
        self.commit(self.data(target='individual',individual=self.tenant.pk,issued_on=str(day),due_on=str(day),discount='1000,50'))
        d=Debt.objects.get(); self.assertEqual(d.net_amount,0); self.assertEqual(balances(self.site)[self.a.pk]['late'],0); self.assertNotContains(self.client.get('/borclar/?durum=late'),'Aralık aidatı')
        self.tenant.ended_on=day; self.tenant.save(); d.refresh_from_db(); self.assertEqual(d.person_id,self.tenant.person_id)

    def test_viewer_and_cross_site(self):
        batch=DebtBatch.objects.create(site=self.other,token=uuid4(),creator_name='other')
        d=Debt.objects.create(batch=batch,apartment=self.d,person=self.foreign.person,person_name='Yabancı',role='owner',category='dues',description='Gizli borç',issued_on=self.today,due_on=self.today,amount=10)
        self.assertNotContains(self.client.get('/borclar/'),'Gizli borç'); self.assertEqual(self.client.get(f'/borclar/{d.pk}/iptal/').status_code,404)
        c=Client(); c.force_login(self.viewer); self.assertEqual(c.get('/borclar/').status_code,200); self.assertEqual(c.post('/borclar/yeni/',self.data()).status_code,403); self.assertNotContains(c.get('/borclar/'),'Yeni borçlandırma')

    def test_changed_recipients_require_preview_again(self):
        data=self.data(); p=self.preview(data); self.tenant.person.name='Yeni ad'; self.tenant.person.save()
        r=self.client.post('/borclar/yeni/',data|dict(confirm='1',preview_token=p['token'])); self.assertTrue(r.context['form'].errors); self.assertFalse(Debt.objects.exists())
