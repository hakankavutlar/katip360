import csv
import io
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.utils import timezone
from .models import Site, Membership, Apartment, Person, DebtBatch, Debt, Payment, PaymentAllocation, Expense, ExpensePayment, TreasuryAccount, TreasuryTransfer
from .report_service import financial_report


class ReportTests(TestCase):
    def setUp(self):
        self.today=timezone.localdate()
        self.end=self.today-timedelta(days=1)
        self.start=self.end-timedelta(days=40)
        self.old=self.start-timedelta(days=10)
        self.site=Site.objects.create(name='Test apartmanı')
        self.user=get_user_model().objects.create_user(username='reporter')
        Membership.objects.create(user=self.user,site=self.site,role='viewer')
        self.client.force_login(self.user)
        self.apt=Apartment.objects.create(site=self.site,number=1)
        self.person=Person.objects.create(site=self.site,name='Malik')
        self.debt=self.make_debt(self.start,1000,100)
        self.prior=self.make_debt(self.old,300,0)
        self.payment=self.make_payment(self.end,800)
        self.allocate(self.payment,self.debt,400,self.end)
        self.allocate(self.payment,self.prior,300,self.end)
        self.expense=Expense.objects.create(site=self.site,category='=Tehlikeli',supplier='Firma',description='Fatura',issued_on=self.start,due_on=self.start,amount=600,token=uuid4(),creator_name='test')
        self.payout=ExpensePayment.objects.create(expense=self.expense,amount=200,paid_on=self.end,method='cash',token=uuid4(),creator_name='test')
    def make_debt(self,day,amount,discount):
        batch=DebtBatch.objects.create(site=self.site,token=uuid4(),creator_name='test')
        return Debt.objects.create(batch=batch,apartment=self.apt,person=self.person,person_name='Malik',role='owner',category='dues',description='Aidat',issued_on=day,due_on=day,amount=amount,discount=discount)
    def make_payment(self,day,amount):
        return Payment.objects.create(apartment=self.apt,person=self.person,person_name='Malik',amount=amount,paid_on=day,method='cash',token=uuid4(),creator_name='test')
    def allocate(self,p,d,amount,day):
        return PaymentAllocation.objects.create(payment=p,debt=d,amount=amount,applied_on=day,creator_name='test')
    def report(self,end=None): return financial_report(self.site,self.start,end or self.end)
    def params(self,**kwargs): return dict(start=self.start,end=self.end)|kwargs
    def test_metrics_separate_cash_accrual_and_allocation(self):
        r=self.report(); t=r['total']
        for key,value in dict(gross=1000,discount=100,billed=900,collected=400,receipts=800,expenses=600,payouts=200,net=600).items(): self.assertEqual(t[key],value,key)
        self.assertEqual(t['rate'],Decimal('44.4'))
        self.assertEqual(r['remaining'],500); self.assertEqual(r['overdue'],500); self.assertEqual(r['advance'],100); self.assertEqual(r['expense_remaining'],400)
        self.assertEqual(r['unassigned_in'],800); self.assertEqual(r['unassigned_out'],200)
        self.assertEqual(sum(m['billed'] for m in r['rows']),900)
    def test_later_allocation_and_cancellation(self):
        self.allocate(self.payment,self.debt,100,self.today)
        self.payment.cancelled_at=timezone.now(); self.payment.save()
        self.payout.cancelled_at=timezone.now(); self.payout.save()
        self.assertEqual(self.report()['total']['collected'],400)
        self.assertEqual(self.report()['total']['payouts'],200)
        r=self.report(self.today); self.assertEqual(r['total']['collected'],0); self.assertEqual(r['total']['receipts'],0); self.assertEqual(r['total']['payouts'],0); self.assertEqual(r['remaining'],1200)
    def test_future_allocation_excluded(self):
        self.allocate(self.payment,self.debt,100,self.today)
        self.assertEqual(self.report()['advance'],100)
        self.assertEqual(self.report(self.today)['advance'],0)
    def test_transfer_and_opening_not_income(self):
        a=TreasuryAccount.objects.create(site=self.site,name='Kasa',kind='cash',opening_on=self.start,opening_balance=1000,creator_name='test')
        b=TreasuryAccount.objects.create(site=self.site,name='Banka',kind='bank',opening_on=self.start,opening_balance=500,creator_name='test')
        TreasuryTransfer.objects.create(site=self.site,source=a,target=b,amount=500,moved_on=self.end,description='Virman',token=uuid4(),creator_name='test')
        self.payment.treasury_account=a; self.payment.save()
        self.assertEqual(self.report()['total']['receipts'],800); self.assertEqual(self.report()['total']['net'],600); self.assertEqual(self.report()['unassigned_in'],0)
    def test_isolation_and_export(self):
        other=Site.objects.create(name='Gizli apartman')
        Expense.objects.create(site=other,category='Gizli kategori',supplier='Gizli firma',description='Gizli',issued_on=self.start,due_on=self.start,amount=99999,token=uuid4(),creator_name='test')
        response=self.client.get('/raporlar/',self.params()); self.assertEqual(response.status_code,200); self.assertContains(response,'Aylık karşılaştırma'); self.assertNotContains(response,'Gizli kategori'); self.assertEqual(response.context['report']['total']['expenses'],600)
        response=self.client.get('/raporlar/',self.params(format='csv')); self.assertEqual(response.status_code,200); self.assertIn('attachment',response['Content-Disposition']); self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        rows=list(csv.reader(io.StringIO(response.content.decode('utf-8-sig')),delimiter=';'))
        self.assertTrue(any(r and r[0]=="'=Tehlikeli" for r in rows)); self.assertTrue(any(r and r[0]=='Toplam' and r[5]=='44,4' for r in rows)); self.assertNotIn('Gizli',response.content.decode())
        self.assertEqual(Client().get('/raporlar/',self.params(format='csv')).status_code,302)
    def test_invalid_ranges_and_default(self):
        for params in [self.params(start=self.today,end=self.end),self.params(end=self.today+timedelta(days=1)),self.params(start=self.end-timedelta(days=731)),self.params(start='bozuk')]:
            self.assertIsNone(self.client.get('/raporlar/',params).context['report']); self.assertEqual(self.client.get('/raporlar/',params|{'format':'csv'}).status_code,400)
        self.assertEqual(len(self.client.get('/raporlar/').context['report']['rows']),6)
    def test_no_debt_rate_and_partial_month(self):
        r=financial_report(self.site,self.end,self.end)
        self.assertIsNone(r['total']['rate']); self.assertEqual(r['total']['receipts'],800); self.assertTrue(r['rows'][0]['partial'])
