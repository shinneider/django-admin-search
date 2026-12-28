# -*- coding: utf-8 -*-
from django.contrib import messages
from django.contrib.admin import ModelAdmin
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from django_admin_search import utils


class AdvancedSearchAdmin(ModelAdmin):
    """
        class to add custom filters in django admin
    """
    change_list_template = 'admin/custom_change_list.html'

    def get_queryset(self, request):
        """
            override django admin 'get_queryset'
        """
        queryset = super().get_queryset(request)
        try:
            return queryset.filter(self.advanced_search_query(request))
        except Exception:  # pylint: disable=broad-except
            messages.add_message(request, messages.ERROR, 'Filter not applied, error has occurred')
            return queryset.none()

    def changelist_view(self, request, extra_context=None):
        """
            Append custom form to page render
        """
        extra_context = extra_context or {}
        if hasattr(self, 'search_form'):
            search_form_data, _ = self.get_advanced_search(request)
            self.remove_advanced_search_terms(request.GET, search_form_data)
            extra_context.update({'asf': search_form_data})

        return super().changelist_view(request, extra_context=extra_context)

    def get_advanced_search(self, request):
        """
            Bound search form and filled-in fields of this request.
            Kept on the request, because one admin instance serves all requests concurrently.
        """
        if not hasattr(request, 'advanced_search'):
            request.advanced_search = {}
        if self not in request.advanced_search:
            search_form_data = None
            if hasattr(self, 'search_form'):
                search_form_data = self.search_form(request.GET.dict())
            request.advanced_search[self] = (
                search_form_data, self.extract_advanced_search_terms(request.GET, search_form_data))
        return request.advanced_search[self]

    @staticmethod
    def extract_advanced_search_terms(request_get, search_form_data):
        """
            allow to extract field values from request
        """
        advanced_search_fields = {}

        if search_form_data is not None:
            for key in search_form_data.fields.keys():
                temp = request_get.getlist(key)
                if temp:  # there is a field but it's empty so it's useless
                    advanced_search_fields[key] = temp

        return advanced_search_fields

    @staticmethod
    def remove_advanced_search_terms(request_get, search_form_data):
        """
            remove the search form fields from request, so the changelist doesn't see them as lookups
        """
        request_get._mutable = True  # pylint: disable=protected-access

        for key in search_form_data.fields.keys():
            request_get.pop(key, None)

        request_get._mutable = False  # pylint: disable=protected-access

    @staticmethod
    def get_request_field_value(field, advanced_search_fields):
        """
            check if field has value passed on request
        """
        if field in advanced_search_fields:
            value = advanced_search_fields[field][0]
            return bool(value), value

        return False, None

    @staticmethod
    def get_field_value_default(field, form_field, field_value, has_field_value, request):
        """
            mount default field value
        """
        if has_field_value:
            field_name = form_field.widget.attrs.get('filter_field', field)
            field_filter = field_name + form_field.widget.attrs.get('filter_method', '')

            try:
                field_value = utils.format_data(form_field, field_value)  # format by field type
                return Q(**{field_filter: field_value})
            except ValidationError:
                messages.add_message(request, messages.ERROR, _(
                    f"Filter in field `{field_name}` ignored, because value `{field_value}` isn't valid."))
            except Exception:  # pylint: disable=broad-except
                messages.add_message(request, messages.ERROR, _(
                    f"Filter in field `{field_name}` ignored, an error has occurred in filtering."))

        return Q()

    def get_field_value(self, field, form_field, field_value, has_field_value, request):
        """
            allow to override default field query
        """
        if hasattr(self, ('search_' + field)):
            return getattr(self, 'search_' + field)(field, field_value, form_field, request,
                                                    self.get_advanced_search(request)[1])

        return self.get_field_value_default(field, form_field, field_value, has_field_value, request)

    def advanced_search_query(self, request):
        """
            Get form and mount filter query if form is not none
        """
        query = Q()
        search_form_data, advanced_search_fields = self.get_advanced_search(request)

        if search_form_data is None:
            return query

        for field, form_field in search_form_data.fields.items():
            has_field_value, field_value = self.get_request_field_value(field, advanced_search_fields)
            query &= self.get_field_value(field, form_field, field_value, has_field_value, request)

        return query
