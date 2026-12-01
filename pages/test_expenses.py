from datetime import timedelta
from decimal import Decimal
from tempfile import TemporaryDirectory
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from .models import TreasuryAccount, Site, Membership, Expense, ExpensePayment, ExpenseDocument, ExpenseCategory, Payment
from .expense_service import expense_rows


@override_settings(HISTORY_EDIT_PIN='1234')
class ExpenseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today=timezone.localdate(); cls.site=Site.objects.create(name='A'); cls.other=Site.objects.create(name='B')
        cls.bank=TreasuryAccount.objects.create(site=cls.site,name='Test banka',kind='bank',opening_on=cls.today-timedelta(days=90),opening_balance=10000,creator_name='test')
        cls.manager=get_user_model().objects.create_user(username='expense-manager'); cls.viewer=get_user_model().objects.create_user(username='expense-viewer')
        Membership.objects.create(user=cls.manager,site=cls.site,role='manager'); Membership.objects.create(user=cls.viewer,site=cls.site,role='viewer')
    def setUp(self): self.client.force_login(self.manager)
    def data(self,**kwargs): return dict(token=str(uuid4()),category='Elektrik',supplier='Tedarikçi A',description='Ortak alan faturası',invoice_number='F001',issued_on=str(self.today),due_on=str(self.today),amount='1000')|kwargs
    def create(self,**kwargs):
        r=self.client.post('/giderler/yeni/',self.data(**kwargs)); self.assertEqual(r.status_code,302); return Expense.objects.latest('pk')
    def url(self,e,suffix=''): return f'/giderler/{e.pk}/'+suffix
    def payment(self,**kwargs): return dict(token=str(uuid4()),amount='250,50',paid_on=str(self.today),method='transfer',treasury_account=self.bank.pk,reference='D001')|kwargs
    def row(self,e): return expense_rows(e.site).get(pk=e.pk)
    def test_create_and_duplicate(self):
        data=self.data(); self.assertEqual(self.client.post('/giderler/yeni/',data).status_code,302); self.assertEqual(self.client.post('/giderler/yeni/',data).status_code,302); self.assertEqual(Expense.objects.count(),1)
        e=Expense.objects.get(); self.assertEqual(e.created_by,self.manager); self.assertEqual(self.row(e).remaining,1000)
        for path in ('/','/giderler/',self.url(e),'/giderler/yeni/',self.url(e,'ode/'),'/giderler/kategoriler/'):
            self.assertEqual(self.client.get(path).status_code,200)
    def test_partial_full_and_duplicate_payment(self):
        e=self.create(); data=self.payment(); self.assertEqual(self.client.post(self.url(e,'ode/'),data).status_code,302); self.assertEqual(self.client.post(self.url(e,'ode/'),data).status_code,302); self.assertEqual(ExpensePayment.objects.count(),1); self.assertEqual(self.row(e).remaining,Decimal('749.50')); self.assertContains(self.client.get(self.url(e)),'Kısmi ödeme')
        self.assertEqual(self.client.post(self.url(e,'ode/'),self.payment(amount='749,50')).status_code,302); self.assertEqual(self.row(e).remaining,0); self.assertContains(self.client.get('/giderler/?durum=paid'),'Ortak alan faturası'); self.assertEqual(Payment.objects.count(),0)
    def test_validation(self):
        for data in (self.data(amount='0'),self.data(amount='-1'),self.data(category='yok'),self.data(due_on=str(self.today-timedelta(days=1))),self.data(issued_on=str(self.today+timedelta(days=1)))):
            self.assertTrue(self.client.post('/giderler/yeni/',data).context['form'].errors)
        e=self.create()
        for data in (self.payment(amount='1001'),self.payment(amount='0'),self.payment(paid_on=str(self.today-timedelta(days=1))),self.payment(paid_on=str(self.today+timedelta(days=1)))):
            self.assertTrue(self.client.post(self.url(e,'ode/'),data).context['form'].errors)
        self.assertEqual(ExpensePayment.objects.count(),0)
    def test_cancellation(self):
        e=self.create(); self.client.post(self.url(e,'ode/'),self.payment()); p=e.payments.get()
        self.assertTrue(self.client.post(self.url(e,'iptal/'),{'reason':'Hata'}).context['form'].errors)
        self.assertEqual(self.client.post(self.url(e,f'odeme/{p.pk}/iptal/'),{'reason':'Yanlış ödeme'}).status_code,302); p.refresh_from_db(); self.assertEqual(p.cancelled_by,self.manager); self.assertEqual(self.row(e).remaining,1000)
        self.assertEqual(self.client.post(self.url(e,'iptal/'),{'reason':'Yanlış fatura'}).status_code,302); e.refresh_from_db(); self.assertEqual(e.cancellation_reason,'Yanlış fatura'); self.assertEqual(self.client.get('/giderler/').context['expense_total'],'0,00 TL'); self.assertContains(self.client.get('/giderler/?durum=cancelled'),'Ortak alan faturası')
    def test_history_and_late(self):
        day=str(self.today-timedelta(days=1)); data=self.data(issued_on=day,due_on=day); self.assertTrue(self.client.post('/giderler/yeni/',data).context['form'].errors)
        self.client.post('/ayarlar/gecmis/',{'pin':'1234'}); e=self.create(issued_on=day,due_on=day); self.assertContains(self.client.get('/giderler/?durum=late'),'Ortak alan faturası'); self.assertEqual(self.client.post(self.url(e,'ode/'),self.payment(paid_on=day)).status_code,302)
        self.client.post('/ayarlar/gecmis/',{'action':'lock'}); self.assertEqual(self.client.post(self.url(e,'iptal/'),{'reason':'Hata'}).status_code,403); self.assertEqual(self.client.post(self.url(e,f'odeme/{e.payments.get().pk}/iptal/'),{'reason':'Hata'}).status_code,403)
    def test_categories_and_search(self):
        self.assertEqual(self.client.post('/giderler/kategoriler/',{'name':'Bahçe'}).status_code,302); self.assertTrue(self.client.post('/giderler/kategoriler/',{'name':'BAHÇE'}).context['form'].errors); ExpenseCategory.objects.create(site=self.other,name='Gizli kategori'); self.assertNotContains(self.client.get('/giderler/yeni/'),'Gizli kategori'); self.create(category='Bahçe'); self.assertContains(self.client.get('/giderler/?q=F001&kategori=Bahçe'),'Ortak alan faturası'); self.assertNotContains(self.client.get('/giderler/?q=bulunmaz'),'Ortak alan faturası')
    def test_isolation_and_viewer(self):
        e=self.create(); foreign=Expense.objects.create(site=self.other,**(self.data(description='Gizli fatura')|{'creator_name':'test'})); p=ExpensePayment.objects.create(expense=foreign,amount=1,paid_on=self.today,method='cash',token=uuid4(),creator_name='test')
        self.assertNotContains(self.client.get('/giderler/'),'Gizli fatura'); self.assertEqual(self.client.get(self.url(foreign)).status_code,404); self.assertEqual(self.client.post(self.url(e,f'odeme/{p.pk}/iptal/'),{'reason':'Hata'}).status_code,404)
        c=Client(); c.force_login(self.viewer); self.assertEqual(c.get(self.url(e)).status_code,200)
        for path in ('/giderler/yeni/','/giderler/kategoriler/',self.url(e,'ode/'),self.url(e,'iptal/'),self.url(e,'belge-ekle/')): self.assertEqual(c.post(path,{}).status_code,403)
    def test_documents(self):
        e=self.create(); other=self.create(); url=self.url(e,'belge-ekle/'); payload=dict(description='Fatura',document_date=str(self.today))
        with TemporaryDirectory() as tmp, self.settings(MEDIA_ROOT=tmp):
            r=self.client.post(url,payload|{'file':SimpleUploadedFile('bad.pdf',b'bad')}); self.assertTrue(r.context['form'].errors)
            r=self.client.post(url,payload|{'file':SimpleUploadedFile('fatura.pdf',b'%PDF-1.7\n')}); self.assertEqual(r.status_code,302); d=ExpenseDocument.objects.get(); self.assertEqual(d.uploaded_by,self.manager); self.assertContains(self.client.get(self.url(e)),'fatura.pdf'); r=self.client.get(self.url(e,f'belge/{d.pk}/')); self.assertEqual(r.status_code,200); self.assertEqual(b''.join(r.streaming_content),b'%PDF-1.7\n'); r.close(); self.assertEqual(self.client.get(self.url(other,f'belge/{d.pk}/')).status_code,404)
            e.site=self.other; e.save(update_fields=['site']); self.assertEqual(self.client.get(self.url(e,f'belge/{d.pk}/')).status_code,404)
