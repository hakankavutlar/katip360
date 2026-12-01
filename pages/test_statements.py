from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from .models import Site, Membership, Apartment, Person, Occupancy, DebtBatch, Debt, Payment, PaymentAllocation
from .payment_service import debt_rows, payment_rows, site_payments
from .debt_service import site_debts
from .statement_service import statement


class StatementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.old = cls.today-timedelta(days=10)
        cls.site = Site.objects.create(name='Apartman A')
        cls.other = Site.objects.create(name='Apartman B')
        cls.a = Apartment.objects.create(site=cls.site,number=1)
        cls.b = Apartment.objects.create(site=cls.site,number=2)
        cls.foreign_a = Apartment.objects.create(site=cls.other,number=1)
        cls.p = Person.objects.create(site=cls.site,name='Eski Kiracı')
        cls.new = Person.objects.create(site=cls.site,name='Yeni Kiracı')
        cls.foreign = Person.objects.create(site=cls.other,name='Gizli Kişi')
        for a,p in [(cls.a,cls.p),(cls.a,cls.new),(cls.b,cls.p),(cls.foreign_a,cls.foreign)]:
            Occupancy.objects.create(apartment=a,person=p,role='tenant',started_on=cls.old,ended_on=cls.old if p==cls.p else None)
        cls.user = get_user_model().objects.create_user(username='viewer')
        Membership.objects.create(site=cls.site,user=cls.user,role='viewer')

    def setUp(self):
        self.client.force_login(self.user)
        self.url=reverse('statement_detail',args=[self.a.number,self.p.pk])

    def debt(self, amount='100', discount='10', day=None, a=None, p=None):
        a,p=a or self.a,p or self.p
        day=day or self.old
        batch=DebtBatch.objects.create(site=a.site,token=uuid4(),creator_name='borç yazan')
        return Debt.objects.create(batch=batch,apartment=a,person=p,person_name=p.name,role='tenant',category='dues',description='Test aidat',issued_on=day,due_on=day,amount=Decimal(amount),discount=Decimal(discount),discount_reason='Test indirimi')

    def payment(self, amount='120', day=None, a=None, p=None):
        a,p=a or self.a,p or self.p
        return Payment.objects.create(apartment=a,person=p,person_name=p.name,amount=Decimal(amount),paid_on=day or self.old,method='transfer',reference='DEK-1',creator_name='tahsilatçı',token=uuid4())

    def allocate(self,p,d,amount='90',day=None):
        return PaymentAllocation.objects.create(payment=p,debt=d,amount=Decimal(amount),applied_on=day or self.old,creator_name='mahsupçu')

    def result(self, **kwargs): return statement(self.site,self.a,self.p,**kwargs)

    def test_debt_discount_payment_advance_and_allocation(self):
        d=self.debt(); p=self.payment(); self.allocate(p,d)
        r=self.result(); self.assertEqual([e.kind for e in r['rows']],['Borç','İndirim','Tahsilat','Borç mahsup']); self.assertEqual(r['debit_total'],100); self.assertEqual(r['credit_total'],130); self.assertEqual(r['remaining'],0); self.assertEqual(r['advance'],30); self.assertEqual(r['balance'],-30)
        self.assertEqual(r['rows'][-1].debit+r['rows'][-1].credit,0)
        self.assertEqual(r['remaining'],debt_rows(site_debts(self.site)).get(pk=d.pk).remaining)
        self.assertEqual(r['advance'],payment_rows(site_payments(self.site)).get(pk=p.pk).credit_amount)
        self.assertContains(self.client.get(self.url),'DEK-1')

    def test_later_advance_and_period_opening(self):
        p=self.payment('150'); d=self.debt('100','0',self.today); self.allocate(p,d,'100',self.today)
        r=self.result(start=self.today,end=self.today); self.assertEqual(r['opening_advance'],150); self.assertEqual(r['opening_balance'],-150); self.assertEqual(r['balance'],-50); self.assertEqual(r['advance'],50); self.assertEqual(r['credit_total'],0)
        before=self.result(end=self.today-timedelta(days=1)); self.assertEqual(before['advance'],150); self.assertEqual(before['remaining'],0)
        response=self.client.get(self.url,{'start':str(self.today),'end':str(self.today)}); self.assertEqual(response.context['statement']['opening_advance'],150)

    def test_cancellation_reverses_on_actual_day(self):
        d=self.debt(); p=self.payment(); self.allocate(p,d)
        p.cancelled_at=timezone.now(); p.cancellation_reason='Yanlış kayıt'; p.canceller_name='iptal eden'; p.save()
        r=self.result(); self.assertEqual(r['remaining'],90); self.assertEqual(r['advance'],0); self.assertEqual(r['balance'],90); self.assertEqual(r['rows'][-1].kind,'Tahsilat iptali'); self.assertEqual(r['rows'][-1].debit,120)
        before=self.result(end=self.today-timedelta(days=1)); self.assertEqual(before['balance'],-30)
        d.cancelled_at=timezone.now(); d.save(); r=self.result(); self.assertEqual(r['remaining'],0); self.assertEqual(r['advance'],0); self.assertEqual(r['balance'],0)

    def test_independent_debt_and_credit(self):
        self.debt('100','0'); self.payment('150'); r=self.result(); self.assertEqual(r['remaining'],100); self.assertEqual(r['advance'],150); self.assertEqual(r['balance'],-50)

    def test_account_scope_and_viewer(self):
        self.debt('100','0'); self.debt('999','0',a=self.b); self.debt('888','0',p=self.new); self.debt('777','0',a=self.foreign_a,p=self.foreign)
        self.assertEqual(self.result()['remaining'],100)
        self.assertContains(self.client.get(self.url),'Eski Kiracı'); self.assertNotContains(self.client.get(self.url),'Yeni Kiracı'); self.assertEqual(self.client.get(reverse('statement_detail',args=[1,self.foreign.pk])).status_code,404)
        self.assertEqual(self.client.get(reverse('statement_detail',args=[2,self.new.pk])).status_code,404)
        self.assertEqual(self.client.post(self.url).status_code,405)
        self.assertEqual(Client().get(self.url).status_code,302)
        self.assertNotContains(self.client.get(reverse('statements')),'Gizli Kişi')

    def test_invalid_and_empty_period(self):
        for params in ({'start':'wrong'},{'start':str(self.today),'end':str(self.old)}):
            r=self.client.get(self.url,params); self.assertTrue(r.context['form'].errors); self.assertIsNone(r.context['statement'])
        self.assertContains(self.client.get(self.url),'Seçilen dönemde hesap hareketi yok.')
        self.debt(); r=self.result(start=self.today); self.assertEqual(r['rows'],[]); self.assertEqual(r['opening_balance'],90); self.assertEqual(r['balance'],90)

    def test_financial_account_survives_relation_correction(self):
        self.debt(); Occupancy.objects.filter(apartment=self.a,person=self.p).delete()
        self.assertContains(self.client.get(self.url),'Eski Kiracı'); self.assertContains(self.client.get('/daireler/1/ekstreler/'),'Eski Kiracı')
