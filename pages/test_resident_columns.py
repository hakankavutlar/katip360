from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.utils import timezone
from .models import Site, Membership, Apartment, Person, Occupancy, OwnerResidence, ResidentListPreference
from .resident_columns import COLUMNS, DEFAULT_VISIBLE


class ResidentColumnsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='columns-manager')
        cls.viewer = get_user_model().objects.create_user(username='columns-viewer')
        cls.outsider = get_user_model().objects.create_user(username='columns-outsider')
        cls.site = Site.objects.create(name='A')
        cls.other = Site.objects.create(name='B')
        Membership.objects.create(user=cls.user, site=cls.site, role='manager')
        Membership.objects.create(user=cls.user, site=cls.other, role='viewer')
        Membership.objects.create(user=cls.viewer, site=cls.site, role='viewer')
        apt = Apartment.objects.create(site=cls.site, number=1)
        owner = Person.objects.create(site=cls.site, name='Malik', phone='05550001122', email='owner@example.com')
        cls.day = timezone.localdate() - timedelta(days=10)
        cls.ownership = Occupancy.objects.create(apartment=apt, person=owner, role='owner', started_on=cls.day)
        cls.period = OwnerResidence.objects.create(ownership=cls.ownership, started_on=None)
        Apartment.objects.create(site=cls.other, number=2)

    def setUp(self):
        self.client.force_login(self.user)

    def keys(self, client=None):
        return [c['key'] for c in (client or self.client).get('/daireler/').context['columns']]

    def save(self, visible, order=None, client=None, **extra):
        return (client or self.client).post('/daireler/ozellikler/', {'column_order':list(COLUMNS) if order is None else order, 'visible_columns':visible, **extra})

    def test_default_and_fixed_action(self):
        self.assertEqual(self.keys(), DEFAULT_VISIBLE)
        response = self.client.get('/daireler/')
        self.assertContains(response, 'ⓘ Detay')
        self.assertNotContains(response, 'data-column="owner_email"')
        self.assertContains(response, 'Özellikler')

    def test_order_visibility_and_persistence(self):
        order = list(reversed(COLUMNS))
        self.assertRedirects(self.save(['number','owner_phone','owner_name'], order), '/daireler/')
        expected = [k for k in order if k in ['number','owner_phone','owner_name']]
        self.assertEqual(self.keys(), expected)
        c = Client(); c.force_login(self.user)
        self.assertEqual(self.keys(c), expected)
        response = c.get('/daireler/')
        html = response.content.decode()
        self.assertLess(html.index('data-column="owner_phone"'), html.index('data-column="number"'))
        self.assertContains(response, '05550001122')
        self.assertNotContains(response, 'data-column="role"')

    def test_user_and_site_isolation(self):
        self.save(['owner_name'])
        c = Client(); c.force_login(self.viewer)
        self.assertEqual(self.keys(c), DEFAULT_VISIBLE)
        self.assertRedirects(self.save(['number'], client=c), '/daireler/')
        self.assertEqual(self.keys(c), ['number'])
        self.assertEqual(self.keys(), ['owner_name'])
        self.client.post('/apartman-sec/', {'site_id':self.other.pk})
        self.assertEqual(self.keys(), DEFAULT_VISIBLE)
        self.save(['role'])
        self.client.post('/apartman-sec/', {'site_id':self.site.pk})
        self.assertEqual(self.keys(), ['owner_name'])

    def test_validation(self):
        self.save(['number'])
        for order, visible in [(list(COLUMNS), []), (list(COLUMNS), ['number','bogus']), (list(COLUMNS), ['number','number']), (['number']*len(COLUMNS), ['number']), (list(COLUMNS)[:-1]+['bogus'], ['number'])]:
            self.assertEqual(self.save(visible, order).status_code, 200)
            self.assertEqual(self.keys(), ['number'])

    def test_reset_and_query(self):
        self.assertRedirects(self.save(['name'], q='Malik & 1'), '/daireler/?q=Malik+%26+1', fetch_redirect_response=False)
        self.assertRedirects(self.client.post('/daireler/ozellikler/', {'action':'reset'}), '/daireler/')
        self.assertEqual(self.keys(), DEFAULT_VISIBLE)
        self.assertFalse(ResidentListPreference.objects.filter(user=self.user,site=self.site).exists())

    def test_real_dates_and_unknown(self):
        self.save(['owner_since','resident_since','resident_email'])
        row = self.client.get('/daireler/').context['rows'][0]
        self.assertEqual(row['owner_since'], self.day.strftime('%d.%m.%Y'))
        self.assertEqual(row['resident_since'], 'Bilinmiyor')
        self.assertEqual(row['resident_email'], 'owner@example.com')
        self.period.started_on = self.day + timedelta(days=3)
        self.period.save()
        row = self.client.get('/daireler/').context['rows'][0]
        self.assertEqual(row['resident_since'], self.period.started_on.strftime('%d.%m.%Y'))

    def test_hidden_columns_search_and_empty(self):
        self.save(['role'])
        self.assertEqual(len(self.client.get('/daireler/?q=Malik').context['rows']), 1)
        self.assertContains(self.client.get('/daireler/?q=NotFound'), 'colspan="2"')
        self.assertContains(self.client.get('/daireler/'), 'ⓘ Detay')

    def test_access_and_csrf(self):
        c = Client(); self.assertEqual(c.get('/daireler/ozellikler/').status_code,302)
        c.force_login(self.outsider); self.assertEqual(c.get('/daireler/ozellikler/').status_code,403)
        c = Client(enforce_csrf_checks=True); c.force_login(self.user)
        self.assertEqual(self.save(['number'], client=c).status_code,403)

    def test_saved_schema_evolution(self):
        ResidentListPreference.objects.create(user=self.user,site=self.site,column_order=['name','obsolete','name'],visible_columns=['name','obsolete'])
        self.assertEqual(self.keys(), ['name'])
        specs = self.client.get('/daireler/ozellikler/').context['columns']
        self.assertEqual(len(specs), len(COLUMNS))
        self.assertEqual(specs[0]['key'],'name')
