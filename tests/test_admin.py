import unittest
from threading import Barrier, Thread
from unittest.mock import patch

from django.contrib import messages
from django.contrib.admin.sites import AdminSite
from django.contrib.messages.storage.fallback import FallbackStorage
from django.db.models import Q
from django.forms import CharField, Form, TextInput
from django.http.request import HttpRequest
from django.test import RequestFactory

from django_mock_queries.query import MockModel, MockSet

from django_admin_search.admin import AdvancedSearchAdmin


class TestAdminOverride(unittest.TestCase):
    qs = MockSet(MockModel(pk=0, name='test1'), MockModel(pk=1, name='test2'),
                 MockModel(pk=2, name='test3'))

    @patch.object(AdvancedSearchAdmin, 'advanced_search_query')
    @patch('django_admin_search.admin.super')
    def test_get_queryset(self, admin_super, mock_advanced_search_query):
        admin_super().get_queryset.return_value = self.qs
        mock_advanced_search_query.return_value = ~Q(pk=99)

        admin = AdvancedSearchAdmin(model=MockModel, admin_site=AdminSite())

        result = admin.get_queryset({})
        self.assertEqual(result.count(), self.qs.count())

    @patch.object(AdvancedSearchAdmin, 'advanced_search_query')
    @patch('django_admin_search.admin.super')
    def test_get_queryset_by_pk(self, admin_super, mock_advanced_search_query):
        admin_super().get_queryset.return_value = self.qs
        mock_advanced_search_query.return_value = ~Q(pk=2)

        admin = AdvancedSearchAdmin(model=MockModel, admin_site=AdminSite())

        result = admin.get_queryset({})
        self.assertEqual(result.count(), 2)

    @patch.object(AdvancedSearchAdmin, 'advanced_search_query')
    @patch('django_admin_search.admin.super')
    def test_get_queryset_erro_message(self, admin_super, mock_advanced_search_query):
        admin_super().get_queryset.return_value = self.qs
        mock_advanced_search_query.side_effect = Exception('example')

        admin = AdvancedSearchAdmin(model=MockModel, admin_site=AdminSite())
        request = HttpRequest()
        setattr(request, 'session', 'session')
        setattr(request, '_messages', FallbackStorage(request))

        self.assertEqual(admin.get_queryset(request).count(), 0)

        msgs = list(messages.get_messages(request))
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].level_tag, 'error')
        self.assertEqual(msgs[0].message, 'Filter not applied, error has occurred')


class NameSearchForm(Form):
    name = CharField(required=False, widget=TextInput(attrs={'filter_method': '__exact'}))


class NameSearchAdmin(AdvancedSearchAdmin):
    search_form = NameSearchForm


class TestRequestScopedSearch(unittest.TestCase):
    qs = MockSet(MockModel(pk=0, name='test1'), MockModel(pk=1, name='test2'),
                 MockModel(pk=2, name='test3'))

    def setUp(self):
        patcher = patch('django_admin_search.admin.super')
        self.admin_super = patcher.start()
        self.addCleanup(patcher.stop)
        self.admin_super().get_queryset.return_value = self.qs
        self.admin = NameSearchAdmin(model=MockModel, admin_site=AdminSite())
        self.admin_super().changelist_view.side_effect = (
            lambda request, extra_context=None: self.admin.get_queryset(request))

    @staticmethod
    def request(**params):
        request = RequestFactory().get('/', params)
        request.session = 'session'
        request._messages = FallbackStorage(request)  # pylint: disable=protected-access
        return request

    def names(self, queryset):
        return sorted(obj.name for obj in queryset)

    def test_changelist_search_filters_its_own_request(self):
        request = self.request(name='test1')

        self.assertEqual(self.names(self.admin.changelist_view(request)), ['test1'])
        self.assertNotIn('name', request.GET)

    def test_changelist_search_does_not_filter_a_later_request(self):
        self.admin.changelist_view(self.request(name='test1'))

        self.assertEqual(self.names(self.admin.get_queryset(self.request())), ['test1', 'test2', 'test3'])

    def test_concurrent_changelists_each_get_their_own_search(self):
        both_views_started = Barrier(2, timeout=5)

        def changelist_after_the_other_request_started(request, extra_context=None):
            both_views_started.wait()
            return self.admin.get_queryset(request)

        self.admin_super().changelist_view.side_effect = changelist_after_the_other_request_started
        results = {}

        def search(name):
            results[name] = self.names(self.admin.changelist_view(self.request(name=name)))

        threads = [Thread(target=search, args=(name,)) for name in ('test1', 'test2')]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(results, {'test1': ['test1'], 'test2': ['test2']})
