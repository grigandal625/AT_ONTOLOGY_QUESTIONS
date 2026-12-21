from django.test import TestCase
from rest_framework.test import APIClient

from at_ontology_structure.apps.course_structure.enums import DEFAULT_MODEL_SETTINGS
from at_ontology_structure.apps.course_structure.models import OntologyModelSettings
from at_ontology_questions.apps.questions.tests.helpers import auth_as
from at_ontology_questions.apps.questions.tests.helpers import load_test_models


class ModelSettingsAPITestCase(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def setUp(self):
        self.client = APIClient()

    def _payload(self, **overrides):
        payload = {"ontology_model_name": self.model.name, **DEFAULT_MODEL_SETTINGS}
        payload.update(overrides)
        return payload

    def test_defaults_endpoint(self):
        response = self.client.get("/api/ontology-model-settings/defaults/")
        assert response.status_code == 200
        body = response.json()
        assert body["course_element_type_name"] == "CourceDiscipline.vertex_types.CourseElement"
        assert body["section_type_name"] == "CourceDiscipline.vertex_types.Section"
        assert body["hierarchy_relationship_type_name"] == "CourceDiscipline.relationship_types.Hierarchy"
        assert body["section_question_field_name"] == "questions"
        assert body["competence_code_field_name"] == "code"
        assert body["competence_to_element_weight_field_name"] == "weight"

    def test_settings_crud_requires_superuser(self):
        payload = self._payload()
        assert self.client.post("/api/ontology-model-settings/", payload, format="json").status_code == 401
        with auth_as(42, is_superuser=False):
            response = self.client.post(
                "/api/ontology-model-settings/", payload, format="json", HTTP_AUTHORIZATION="Token tok"
            )
        assert response.status_code == 403
        with auth_as(42, is_superuser=True):
            response = self.client.post(
                "/api/ontology-model-settings/", payload, format="json", HTTP_AUTHORIZATION="Token tok"
            )
        assert response.status_code == 201
        settings_id = response.json()["id"]
        response = self.client.get("/api/ontology-model-settings/")
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [settings_id]
        with auth_as(42, is_superuser=True):
            response = self.client.patch(
                f"/api/ontology-model-settings/{settings_id}/",
                {"section_question_field_name": "question"},
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
        assert response.status_code == 200
        assert response.json()["section_question_field_name"] == "question"
        assert self.client.patch(
            f"/api/ontology-model-settings/{settings_id}/",
            {"section_question_field_name": "x"},
            format="json",
        ).status_code == 401
        with auth_as(42, is_superuser=False):
            assert self.client.patch(
                f"/api/ontology-model-settings/{settings_id}/",
                {"section_question_field_name": "x"},
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            ).status_code == 403
        assert self.client.delete(
            f"/api/ontology-model-settings/{settings_id}/"
        ).status_code == 401
        with auth_as(42, is_superuser=False):
            assert self.client.delete(
                f"/api/ontology-model-settings/{settings_id}/",
                HTTP_AUTHORIZATION="Token tok",
            ).status_code == 403
        assert self.client.put(
            f"/api/ontology-model-settings/{settings_id}/",
            self._payload(),
            format="json",
        ).status_code == 401
        with auth_as(42, is_superuser=True):
            response = self.client.delete(
                f"/api/ontology-model-settings/{settings_id}/", HTTP_AUTHORIZATION="Token tok"
            )
        assert response.status_code == 204
        assert not OntologyModelSettings.objects.filter(pk=settings_id).exists()

    def test_option_endpoints_return_db_values(self):
        response = self.client.get(f"/api/ontology-models/{self.model.id}/vertex-types/")
        assert response.status_code == 200
        vertex_types = response.json()
        assert "CourceDiscipline.vertex_types.CourseElement" in vertex_types
        assert "CourceDiscipline.vertex_types.Section" in vertex_types

        response = self.client.get(f"/api/ontology-models/{self.model.id}/relationship-types/")
        assert response.status_code == 200
        assert "CourceDiscipline.relationship_types.Hierarchy" in response.json()

        response = self.client.get(
            f"/api/ontology-models/{self.model.id}/properties/?type_name=CourceDiscipline.vertex_types.CourseElement"
        )
        assert response.status_code == 200
        assert response.json() == ["questions"]

        response = self.client.get(
            f"/api/ontology-models/{self.model.id}/properties/?type_name=CourceDiscipline.vertex_types.Section"
        )
        assert response.status_code == 200
        assert response.json() == ["questions"]

    def test_settings_affect_model_compatibility(self):
        response = self.client.get("/api/ontology-models/?compatible=true")
        assert self.model.name in [item["name"] for item in response.json()]

        payload = self._payload(section_question_field_name="missing_field")
        with auth_as(42, is_superuser=True):
            response = self.client.post(
                "/api/ontology-model-settings/", payload, format="json", HTTP_AUTHORIZATION="Token tok"
            )
        assert response.status_code == 201

        response = self.client.get("/api/ontology-models/")
        by_name = {item["name"]: item for item in response.json()}
        assert by_name[self.model.name]["compatible"] is False
        assert any("missing_field" in error for error in by_name[self.model.name]["errors"])

        settings = OntologyModelSettings.objects.get(ontology_model_name=self.model.name)
        assert settings.section_question_field_name == "missing_field"
