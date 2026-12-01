from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from .models import TreasuryAccount, Site, Membership, Apartment, Person, Occupancy, Debt, DebtBatch, Payment, PaymentAllocation
from .debt_service import balances, site_debts
from .payment_service import debt_rows, payment_rows, site_payments


@override_settings(HISTORY_EDIT_PIN='1234')
class PaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today=timezone.localdate(); cls.site=Site.objects.create(name='A'); cls.other=Site.objects.create(name='B')
        cls.bank=TreasuryAccount.objects.create(site=cls.site,name='Test banka',kind='bank',opening_on=cls.today-timedelta(days=90),opening_balance=10000,creator_name='test')
        cls.manager=get_user_model().objects.create_user(username='pay-manager'); cls.viewer=get_user_model().objects.create_user(username='pay-viewer')
        Membership.objects.create(user=cls.manager,site=cls.site,role='manager'); Membership.objects.create(user=cls.viewer,site=cls.site,role='viewer')
        cls.a=Apartment.objects.create(site=cls.site,number=1); cls.b=Apartment.objects.create(site=cls.site,number=2); cls.c=Apartment.objects.create(site=cls.other,number=1)
        cls.person=Person.objects.create(site=cls.site,name='Eski Kiracı'); cls.new=Person.objects.create(site=cls.site,name='Yeni Kiracı'); cls.foreign=Person.objects.create(site=cls.other,name='Gizli kişi')
        Occupancy.objects.create(apartment=cls.a,person=cls.person,role='tenant',started_on=cls.today-timedelta(days=60),ended_on=cls.today-timedelta(days=1))
        Occupancy.objects.create(apartment=cls.a,person=cls.new,role='tenant',started_on=cls.today)
        Occupancy.objects.create(apartment=cls.b,person=cls.person,role='owner',started_on=cls.today-timedelta(days=60))
        Occupancy.objects.create(apartment=cls.c,person=cls.foreign,role='owner',started_on=cls.today-timedelta(days=60))
    def setUp(self):
        self.client.force_login(self.manager)
        self.url=f'/daireler/1/odeme-ekle/{self.person.pk}/'
    def debt(self,amount=100,days=1,apartment=None,person=None,discount=0):
        a=apartment or self.a; p=person or self.person; day=self.today-timedelta(days=days)
        batch=DebtBatch.objects.create(site=a.site,token=uuid4(),creator_name='test')
        return Debt.objects.create(batch=batch,apartment=a,person=p,person_name=p.name,role='tenant',category='dues',description='Test aidatı',issued_on=day,due_on=day,amount=amount,discount=discount)
    def data(self,amount='50',debts=(),**kwargs):
        return dict(token=str(uuid4()),amount=amount,paid_on=str(self.today),method='transfer',treasury_account=self.bank.pk,reference='ABC',description='Test ödeme',debts=[str(d.pk) for d in debts])|kwargs
    def pay(self,data):
        r=self.client.post(self.url,data); self.assertEqual(r.status_code,302,getattr(r,'context',None) and r.context['form'].errors); return Payment.objects.latest('pk')
    def remaining(self,d): return debt_rows(site_debts(self.site)).get(pk=d.pk).remaining
    def credit(self,p): return payment_rows(site_payments(self.site)).get(pk=p.pk).credit_amount
    def test_partial_updates_all_screens(self):
        d=self.debt(100,discount=10); p=self.pay(self.data('25,50',[d])); self.assertEqual(self.remaining(d),Decimal('64.50')); self.assertEqual(self.credit(p),0); self.assertEqual(balances(self.site)[self.a.pk]['late'],Decimal('64.50'))
        for path in ('/','/borclar/','/daireler/','/daireler/1/'):
            self.assertContains(self.client.get(path),'64,50')
        self.assertContains(self.client.get(f'/odemeler/{p.pk}/'),'ABC'); self.assertContains(self.client.get('/odemeler/'),'25,50')
    def test_multi_debt_fifo_and_credit(self):
        old=self.debt(100,10); new=self.debt(200,2); p=self.pay(self.data('350',[new,old])); self.assertEqual(list(p.allocations.values_list('debt_id','amount')),[(old.pk,Decimal('100')),(new.pk,Decimal('200'))]); self.assertEqual(self.credit(p),50); self.assertEqual(balances(self.site)[self.a.pk]['total'],0); self.assertNotContains(self.client.get('/borclar/?durum=late'),'Test aidatı'); self.assertContains(self.client.get('/borclar/?durum=paid'),'Ödendi')
    def test_apply_credit_no_new_cash(self):
        p=self.pay(self.data('120')); d=self.debt(80,0); url=f'/odemeler/{p.pk}/avans/'; self.assertEqual(self.client.post(url,{'debts':[d.pk]}).status_code,302); self.assertEqual(self.credit(p),40); self.assertEqual(self.remaining(d),0); self.assertEqual(Payment.objects.count(),1); self.assertEqual(p.allocations.get().created_by,self.manager)
    def test_cancel_reopens_and_audit(self):
        d=self.debt(); p=self.pay(self.data('120',[d])); self.assertEqual(self.client.post(f'/odemeler/{p.pk}/iptal/',{'reason':'Hatalı giriş'}).status_code,302); p.refresh_from_db(); self.assertEqual(p.cancelled_by,self.manager); self.assertEqual(p.cancellation_reason,'Hatalı giriş'); self.assertEqual(self.remaining(d),100); self.assertEqual(PaymentAllocation.objects.count(),1); self.assertContains(self.client.get('/odemeler/'),'İptal')
    def test_debt_cancel_guard(self):
        d=self.debt(days=0); p=self.pay(self.data('25',[d])); r=self.client.post(f'/borclar/{d.pk}/iptal/',{'reason':'Hata'}); self.assertEqual(r.status_code,200); self.assertTrue(r.context['form'].errors); d.refresh_from_db(); self.assertIsNone(d.cancelled_at); self.client.post(f'/odemeler/{p.pk}/iptal/',{'reason':'Hata'}); self.assertEqual(self.client.post(f'/borclar/{d.pk}/iptal/',{'reason':'Hata'}).status_code,302)
    def test_scope_and_old_tenant(self):
        own=self.debt(); other=self.debt(apartment=self.b); new=self.debt(person=self.new); foreign=self.debt(apartment=self.c,person=self.foreign)
        for d in (other,new,foreign): self.assertTrue(self.client.post(self.url,self.data('25',[d])).context['form'].errors)
        p=self.pay(self.data('20',[own])); self.assertEqual(p.person_id,self.person.pk); self.assertEqual(self.remaining(new),100); self.assertEqual(self.remaining(other),100); self.assertEqual(self.client.get(f'/daireler/1/odeme-ekle/{self.foreign.pk}/').status_code,404)
        foreign_payment=Payment.objects.create(apartment=self.c,person=self.foreign,person_name='Gizli kişi',amount=99,paid_on=self.today,method='cash',token=uuid4(),creator_name='test'); self.assertEqual(self.client.get(f'/odemeler/{foreign_payment.pk}/').status_code,404); self.assertNotContains(self.client.get('/odemeler/'),'Gizli kişi')
        c=Client(); c.force_login(self.viewer); self.assertEqual(c.get('/odemeler/').status_code,200); self.assertEqual(c.post(self.url,self.data()).status_code,403); self.assertEqual(c.post(f'/odemeler/{p.pk}/iptal/',{'reason':'x'}).status_code,403)
    def test_duplicate_and_validation(self):
        d=self.debt(); data=self.data('100',[d]); p=self.pay(data); self.assertEqual(self.client.post(self.url,data).status_code,302); self.assertEqual(Payment.objects.count(),1); self.assertEqual(p.allocations.count(),1)
        for val in ('0','-10','a','10,123'): self.assertTrue(self.client.post(self.url,self.data(val)).context['form'].errors)
        self.assertTrue(self.client.post(self.url,self.data(paid_on=str(self.today+timedelta(days=1)))).context['form'].errors)
    def test_backdated_pin_and_debt_date(self):
        d=self.debt(days=0); day=self.today-timedelta(days=1); data=self.data('50',paid_on=str(day)); self.assertTrue(self.client.post(self.url,data).context['form'].errors); self.client.post('/ayarlar/gecmis/',{'pin':'1234'}); self.assertTrue(self.client.post(self.url,data|{'debts':[d.pk]}).context['form'].errors); p=self.pay(data); self.assertEqual(p.paid_on,day); self.client.post('/ayarlar/gecmis/',{'action':'lock'}); self.assertEqual(self.client.post(f'/odemeler/{p.pk}/iptal/',{'reason':'x'}).status_code,403)
    def test_get_pages_and_credit_scope(self):
        d=self.debt(); other=self.debt(person=self.new); p=self.pay(self.data('120'))
        for path in ('/odemeler/yeni/', '/daireler/1/odeme-ekle/', self.url, f'/odemeler/{p.pk}/avans/', f'/odemeler/{p.pk}/iptal/'):
            self.assertEqual(self.client.get(path).status_code,200)
        r=self.client.post(f'/odemeler/{p.pk}/avans/',{'debts':[other.pk]}); self.assertTrue(r.context['form'].errors); self.assertEqual(self.credit(p),120)
