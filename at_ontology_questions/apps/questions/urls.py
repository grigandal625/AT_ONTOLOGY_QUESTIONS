from adrf.routers import DefaultRouter
from django.urls import include
from django.urls import path

from at_ontology_questions.apps.questions.views import OntologyModelSettingsViewSet
from at_ontology_questions.apps.questions.views import OntologyModelViewSet
from at_ontology_questions.apps.questions.views import OntologyViewSet
from at_ontology_questions.apps.questions.views import QuestionViewSet

router = DefaultRouter()
router.register(r"ontology-models", OntologyModelViewSet, basename="ontology-models")
router.register(r"ontologies", OntologyViewSet, basename="ontologies")
router.register(
    r"ontology-model-settings",
    OntologyModelSettingsViewSet,
    basename="ontology-model-settings",
)

question_list_view = QuestionViewSet.as_view({"get": "alist", "post": "acreate"})
question_detail_view = QuestionViewSet.as_view(
    {"get": "aretrieve", "patch": "partial_aupdate", "delete": "adestroy"}
)

urlpatterns = [
    path(
        "ontologies/<uuid:ontology_pk>/elements/<uuid:element_pk>/questions/",
        question_list_view,
        name="element-questions",
    ),
    path(
        "ontologies/<uuid:ontology_pk>/elements/<uuid:element_pk>/questions/<uuid:pk>/",
        question_detail_view,
        name="element-question-detail",
    ),
    path("", include(router.urls)),
]
