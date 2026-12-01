from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from .models import Site,Membership,Apartment,Person,Occupancy,Payment,Expense,ExpensePayment,TreasuryAccount,TreasuryTransfer,Debt,DebtBatch
from .treasury_service import ledger,summary,unassigned

@override_settings(HISTORY_EDIT_PIN='1234')
class TreasuryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.day=timezone.localdate(); cls.site=Site.objects.create(name='A'); cls.other=Site.objects.create(name='B')
        cls.manager=get_user_model().objects.create_user(username='treasurer'); cls.viewer=get_user_model().objects.create_user(username='viewer')
        Membership.objects.create(user=cls.manager,site=cls.site,role='manager'); Membership.objects.create(user=cls.viewer,site=cls.site,role='viewer')
        cls.cash=TreasuryAccount.objects.create(site=cls.site,name='Kasa',kind='cash',opening_on=cls.day,opening_balance=1000,creator_name='test')
        cls.bank=TreasuryAccount.objects.create(site=cls.site,name='Banka',kind='bank',opening_on=cls.day,opening_balance=2000,creator_name='test')
        cls.foreign=TreasuryAccount.objects.create(site=cls.other,name='Gizli banka',kind='bank',opening_on=cls.day,opening_balance=9000,creator_name='test')
        cls.apt=Apartment.objects.create(site=cls.site,number=1); cls.person=Person.objects.create(site=cls.site,name='Malik')
        Occupancy.objects.create(apartment=cls.apt,person=cls.person,role='owner',started_on=cls.day)
        cls.expense=Expense.objects.create(site=cls.site,token=uuid4(),category='Su',supplier='Firma',description='Su faturası',issued_on=cls.day,due_on=cls.day,amount=500,creator_name='test')
    def setUp(self):
        self.client.force_login(self.manager); self.pay_url=f'/daireler/1/odeme-ekle/{self.person.pk}/'; self.exp_url=f'/giderler/{self.expense.pk}/ode/'
    def pay_data(self,**kwargs): return dict(token=uuid4(),amount='350',paid_on=self.day,method='cash',treasury_account=self.cash.pk)|kwargs
    def transfer_data(self,**kwargs): return dict(token=uuid4(),amount='250',moved_on=self.day,source=self.cash.pk,target=self.bank.pk,description='Bankaya yatırıldı')|kwargs
    def balance(self,a): return ledger(a)[1]
    def test_payment_expense_and_cancellations(self):
        self.assertEqual(self.client.post(self.pay_url,self.pay_data()).status_code,302); p=Payment.objects.get(); self.assertEqual(self.balance(self.cash),1350)
        self.assertEqual(self.client.post(self.exp_url,self.pay_data(amount='100',treasury_account=self.bank.pk)).status_code,302); e=ExpensePayment.objects.get(); self.assertEqual(self.balance(self.bank),1900); self.assertEqual(summary(self.site)[1],3250)
        self.assertEqual(self.client.post(f'/odemeler/{p.pk}/iptal/',{'reason':'Hata'}).status_code,302); self.assertEqual(self.balance(self.cash),1000)
        self.assertEqual(self.client.post(f'/giderler/{self.expense.pk}/odeme/{e.pk}/iptal/',{'reason':'Hata'}).status_code,302); self.assertEqual(self.balance(self.bank),2000); self.assertEqual([r['kind'] for r in ledger(self.bank)[0]],['Gider ödemesi','İptal'])
    def test_transfer_and_replay(self):
        data=self.transfer_data(); self.assertEqual(self.client.post('/kasa/virman/',data).status_code,302); self.assertEqual(self.client.post('/kasa/virman/',data).status_code,302); t=TreasuryTransfer.objects.get(); self.assertEqual(self.balance(self.cash),750); self.assertEqual(self.balance(self.bank),2250); self.assertEqual(summary(self.site)[1],3000); self.assertContains(self.client.get(f'/kasa/hesap/{self.cash.pk}/'),'Virman çıkışı'); self.assertEqual(self.client.get(f'/kasa/virman/{t.pk}/').status_code,200)
        self.assertEqual(self.client.post(f'/kasa/virman/{t.pk}/iptal/',{'reason':'Yanlış kayıt'}).status_code,302); self.assertEqual(self.balance(self.cash),1000); self.assertEqual(self.balance(self.bank),2000); self.assertEqual(t.pk,TreasuryTransfer.objects.get().pk)
    def test_isolation_and_required_account(self):
        for url in (self.pay_url,self.exp_url):
            for account in ('',self.foreign.pk): self.assertTrue(self.client.post(url,self.pay_data(treasury_account=account)).context['form'].errors)
        self.assertTrue(self.client.post('/kasa/virman/',self.transfer_data(target=self.foreign.pk)).context['form'].errors); self.assertNotContains(self.client.get('/kasa/'),'Gizli banka'); self.assertEqual(self.client.get(f'/kasa/hesap/{self.foreign.pk}/').status_code,404)
        c=Client(); c.force_login(self.viewer); self.assertEqual(c.get('/kasa/').status_code,200); self.assertEqual(c.post('/kasa/yeni/',{}).status_code,403); self.assertEqual(c.post('/kasa/virman/',{}).status_code,403)
    def test_legacy_assignment_and_cutoff(self):
        p=Payment.objects.create(apartment=self.apt,person=self.person,person_name='Malik',amount=100,paid_on=self.day,method='cash',token=uuid4(),creator_name='old')
        old=Payment.objects.create(apartment=self.apt,person=self.person,person_name='Malik',amount=200,paid_on=self.day-timedelta(days=1),method='cash',token=uuid4(),creator_name='old')
        self.assertEqual(unassigned(self.site)[0].count(),2); self.assertEqual(self.balance(self.cash),1000); self.assertEqual(self.client.post(f'/kasa/eski/receipt/{p.pk}/',{'treasury_account':self.cash.pk}).status_code,403)
        self.client.post('/ayarlar/gecmis/',{'pin':'1234'}); self.assertTrue(self.client.post(f'/kasa/eski/receipt/{old.pk}/',{'treasury_account':self.cash.pk}).context['form'].errors)
        self.assertEqual(self.client.post(f'/kasa/eski/receipt/{p.pk}/',{'treasury_account':self.cash.pk}).status_code,302); p.refresh_from_db(); self.assertEqual(p.treasury_assigned_by,'treasurer'); self.assertEqual(self.balance(self.cash),1100); self.assertEqual(unassigned(self.site)[0].count(),1); self.assertEqual(self.client.post(f'/kasa/eski/receipt/{p.pk}/',{'treasury_account':self.bank.pk}).status_code,404)
    def test_advance_no_double_cash(self):
        self.client.post(self.pay_url,self.pay_data()); p=Payment.objects.get(); batch=DebtBatch.objects.create(site=self.site,token=uuid4(),creator_name='test'); debt=Debt.objects.create(batch=batch,apartment=self.apt,person=self.person,person_name='Malik',role='owner',category='dues',description='Aidat',issued_on=self.day,due_on=self.day,amount=100,discount=0)
        self.assertEqual(self.client.post(f'/odemeler/{p.pk}/avans/',{'debts':[debt.pk]}).status_code,302); self.assertEqual(self.balance(self.cash),1350); self.assertEqual(len(ledger(self.cash)[0]),1)
    def test_invalid_dates_transfer_and_account(self):
        yesterday=self.day-timedelta(days=1)
        for data in (self.transfer_data(target=self.cash.pk),self.transfer_data(amount='0'),self.transfer_data(moved_on=yesterday),self.transfer_data(moved_on=self.day+timedelta(days=1))): self.assertTrue(self.client.post('/kasa/virman/',data).context['form'].errors)
        self.assertEqual(TreasuryTransfer.objects.count(),0)
        data=dict(name='Yeni banka',kind='bank',opening_on=yesterday,opening_balance='500'); self.assertTrue(self.client.post('/kasa/yeni/',data).context['form'].errors); self.client.post('/ayarlar/gecmis/',{'pin':'1234'}); self.assertEqual(self.client.post('/kasa/yeni/',data).status_code,302); self.assertTrue(self.client.post('/kasa/yeni/',data).context['form'].errors)
        self.assertTrue(self.client.post(self.pay_url,self.pay_data(paid_on=yesterday)).context['form'].errors)
    def test_dashboard_and_pages(self):
        for url in ('/','/kasa/','/kasa/yeni/','/kasa/virman/',f'/kasa/hesap/{self.cash.pk}/'):
            self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(self.client.get('/').context['cash_total'],'3.000,00 TL')
    def test_negative_balance_visible(self):
        self.assertEqual(self.client.post('/kasa/virman/',self.transfer_data(amount='1500')).status_code,302); self.assertEqual(self.balance(self.cash),-500); self.assertContains(self.client.get('/kasa/'),'Eksi bakiye')
