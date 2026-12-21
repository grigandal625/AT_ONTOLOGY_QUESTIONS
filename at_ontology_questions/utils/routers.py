from adrf.routers import DefaultRouter
from rest_framework_nested.routers import NestedMixin


class NestedDefaultRouter(NestedMixin, DefaultRouter):
    pass
