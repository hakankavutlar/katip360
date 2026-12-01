from datetime import timedelta
from tempfile import TemporaryDirectory
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import Apartment, Site, Membership, Person, Occupancy, OwnerResidence, HistoryChange, PersonDocument


@override_settings(HISTORY_EDIT_PIN='1234')
class HistoryDocumentsTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.media = override_settings(MEDIA_ROOT=self.temp.name)
        self.media.enable()
        self.addCleanup(self.media.disable)
        self.today = timezone.localdate()
        self.old = self.today - timedelta(days=40)
        self.recent = self.today - timedelta(days=10)
        self.site = Site.objects.create(name='A')
        self.other = Site.objects.create(name='B')
        self.manager = get_user_model().objects.create_user(username='manager')
        self.viewer = get_user_model().objects.create_user(username='viewer')
        Membership.objects.create(site=self.site,user=self.manager,role='manager')
        Membership.objects.create(site=self.site,user=self.viewer,role='viewer')
        self.apartment = Apartment.objects.create(site=self.site,number=1,owner_occupies=False)
        self.person = Person.objects.create(site=self.site,name='Malik')
        self.owner = Occupancy.objects.create(apartment=self.apartment,person=self.person,role='owner',started_on=self.old)
        self.foreign_apartment = Apartment.objects.create(site=self.other,number=1)
        self.foreign_person = Person.objects.create(site=self.other,name='Gizli')
        self.foreign = Occupancy.objects.create(apartment=self.foreign_apartment,person=self.foreign_person,role='owner',started_on=self.old)
        self.client.force_login(self.manager)
        self.url = f'/daireler/1/gecmis/iliski/{self.owner.pk}/'

    def unlock(self):
        self.assertRedirects(self.client.post('/ayarlar/gecmis/',{'pin':'1234'}),'/ayarlar/gecmis/')

    def data(self, **kw):
        return dict(person=self.person.pk,started_on=str(self.recent),ended_on='',reason='Tarih düzeltmesi',**kw)

    def test_owner_move_dates_distinct_and_toggle_history(self):
        self.client.post('/daireler/1/oturum/',{'owner_occupies':'1'})
        period = OwnerResidence.objects.get(ownership=self.owner)
        self.assertEqual(period.started_on,self.today)
        response = self.client.get('/daireler/1/')
        self.assertContains(response,'Ev sahipliği geçmişi')
        self.assertContains(response,'Oturum geçmişi')
        self.assertEqual(response.context['residence_history'][0]['start'],self.today)
        self.assertEqual(response.context['owner_history'][0].started_on,self.old)
        self.client.post('/daireler/1/oturum/',{'owner_occupies':'0'})
        period.refresh_from_db()
        self.assertEqual(period.moved_out_on,self.today)
        self.assertEqual(self.client.get('/daireler/').context['rows'][0]['role'],'Boş')
        self.client.post('/daireler/1/oturum/',{'owner_occupies':'1'})
        self.assertEqual(OwnerResidence.objects.filter(ownership=self.owner).count(),2)

    def test_lock_wrong_pin_and_audit(self):
        self.assertEqual(self.client.post(self.url,self.data()).status_code,403)
        self.assertContains(self.client.post('/ayarlar/gecmis/',{'pin':'0000'}),'Özel şifre hatalı')
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.unlock()
        self.assertRedirects(self.client.post(self.url,self.data()),'/daireler/1/')
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.started_on,self.recent)
        change = HistoryChange.objects.get()
        self.assertEqual(change.before['started_on'],str(self.old))
        self.assertEqual(change.after['started_on'],str(self.recent))
        self.assertEqual(change.actor,self.manager)
        self.assertContains(self.client.get('/ayarlar/gecmis/'),'Tarih düzeltmesi')
        self.client.post('/ayarlar/gecmis/',{'action':'lock'})
        self.assertEqual(self.client.get(self.url).status_code,403)

    def test_expired_and_site_switch(self):
        self.unlock()
        session = self.client.session
        state = session['history_unlock']; state['until'] = 0; session['history_unlock'] = state; session.save()
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.unlock()
        Membership.objects.create(site=self.other,user=self.manager,role='manager')
        self.client.post('/apartman-sec/',{'site_id':self.other.pk})
        self.assertEqual(self.client.get(f'/daireler/1/gecmis/iliski/{self.foreign.pk}/').status_code,403)

    def test_foreign_and_viewer(self):
        self.unlock()
        self.assertEqual(self.client.get(f'/daireler/1/gecmis/iliski/{self.foreign.pk}/').status_code,404)
        data = self.data(); data['person'] = self.foreign_person.pk
        self.assertEqual(self.client.post(self.url,data).status_code,200)
        self.assertFalse(HistoryChange.objects.exists())
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.post('/ayarlar/gecmis/',{'pin':'1234'}).status_code,403)
        self.assertEqual(self.client.post(self.url,self.data()).status_code,403)
        self.assertEqual(self.client.get('/daireler/1/belge-ekle/').status_code,403)

    def test_residence_correction_and_conflict(self):
        period = OwnerResidence.objects.create(ownership=self.owner,started_on=None)
        self.unlock()
        url = f'/daireler/1/gecmis/oturum/{period.pk}/'
        self.assertContains(self.client.get('/daireler/1/'),'Bilinmiyor')
        self.assertRedirects(self.client.post(url,{'started_on':str(self.recent),'ended_on':'','reason':'Gerçek tarih bulundu'}),'/daireler/1/')
        period.refresh_from_db()
        self.assertEqual(period.started_on,self.recent)
        data = self.data(); data['started_on'] = str(self.today)
        self.assertEqual(self.client.post(self.url,data).status_code,200)
        self.owner.refresh_from_db(); self.assertEqual(self.owner.started_on,self.old)

    def test_normal_assignment_cannot_rewrite_closed_residence(self):
        period = OwnerResidence.objects.create(ownership=self.owner,started_on=self.old,moved_out_on=self.recent)
        response = self.client.post('/daireler/1/ata/',{'role':'tenant','name':'Kiracı','started_on':str(self.old)})
        self.assertEqual(response.status_code,200)
        period.refresh_from_db(); self.assertEqual(period.moved_out_on,self.recent)
        self.assertFalse(Occupancy.objects.filter(role='tenant',apartment=self.apartment).exists())

    def upload(self, person=None, name='dekont.pdf', content=b'%PDF-1.4\nhello'):
        return self.client.post('/daireler/1/belge-ekle/',{'person':person or self.person.pk,'file':SimpleUploadedFile(name,content),'description':'Aidat dekontu','document_date':str(self.old)})

    def test_document_upload_metadata_download(self):
        self.assertRedirects(self.upload(),'/daireler/1/')
        doc = PersonDocument.objects.get()
        self.assertEqual(doc.person,self.person)
        self.assertEqual(doc.apartment,self.apartment)
        self.assertEqual(doc.document_date,self.old)
        self.assertEqual(doc.uploaded_by,self.manager)
        self.assertEqual(doc.uploader_name,'manager')
        self.assertEqual(timezone.localdate(doc.uploaded_at),self.today)
        self.assertContains(self.client.get('/daireler/1/'),'Aidat dekontu')
        url = f'/daireler/1/belge/{doc.pk}/'
        response = self.client.get(url)
        self.assertEqual(b''.join(response.streaming_content),b'%PDF-1.4\nhello')
        self.assertIn('attachment',response['Content-Disposition'])
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(url).status_code,200)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code,302)

    def test_bad_upload_and_isolation(self):
        self.assertEqual(self.upload(person=self.foreign_person.pk).status_code,200)
        self.assertEqual(self.upload(name='evil.html',content=b'<html>').status_code,200)
        self.assertEqual(self.upload(content=b'not a PDF').status_code,200)
        self.assertFalse(PersonDocument.objects.exists())
        self.upload(); doc = PersonDocument.objects.get()
        Membership.objects.create(site=self.other,user=self.manager,role='manager')
        self.client.post('/apartman-sec/',{'site_id':self.other.pk})
        self.assertEqual(self.client.get(f'/daireler/1/belge/{doc.pk}/').status_code,404)
        self.assertNotContains(self.client.get('/daireler/1/'),'Aidat dekontu')


from django.test import TransactionTestCase
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


class LegacyMigrationTests(TransactionTestCase):
    def test_legacy_owner_migration_preserves_unknown_date(self):
        old_target = [('pages','0002_apartment_owner_occupies_person_email_person_phone')]
        new_target = [('pages','0003_residence_documents_history')]
        executor = MigrationExecutor(connection)
        executor.migrate(old_target)
        try:
            apps = executor.loader.project_state(old_target).apps
            site = apps.get_model('pages','Site').objects.create(name='Legacy')
            apartment = apps.get_model('pages','Apartment').objects.create(site=site,number=1,owner_occupies=True)
            person = apps.get_model('pages','Person').objects.create(site=site,name='Eski malik')
            occupancy = apps.get_model('pages','Occupancy').objects.create(apartment=apartment,person=person,role='owner',started_on=timezone.localdate()-timedelta(days=100))
            executor = MigrationExecutor(connection)
            executor.migrate(new_target)
            period = OwnerResidence.objects.get(ownership_id=occupancy.pk)
            self.assertIsNone(period.started_on)
            self.assertIsNone(period.moved_out_on)
            self.assertEqual(Occupancy.objects.get(pk=occupancy.pk).person.name,'Eski malik')
        finally:
            MigrationExecutor(connection).migrate(new_target)
