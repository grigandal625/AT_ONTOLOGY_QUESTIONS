import os
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import NotFound

from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology.models import VertexPropertyAssignment
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology.apps.ontology_model.models import VertexTypePropertyDefinition
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_questions.apps.questions import service
from at_ontology_questions.apps.questions.tests.helpers import load_test_models


class ReadStructureServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.old_model = load_test_models()

    async def test_list_models_data_reports_compatibility(self):
        data = {m["name"]: m for m in await service.list_models_data()}
        assert data["applied-course-discipline-types-v20_12_2026"]["compatible"] is True
        assert data["applied-course-discipline-types"]["compatible"] is False

    async def test_list_ontologies_public_personal_and_default_models(self):
        public = await structure_service.create_ontology(
            {"name": "Public", "ontology_model_id": str(self.model.id), "is_public": True}, user_id=None
        )
        personal = await structure_service.create_ontology(
            {"name": "Personal", "ontology_model_id": str(self.model.id), "is_public": False}, user_id=42
        )
        result = await service.list_ontologies_data(None, model_names=[self.model.name])
        assert [o["id"] for o in result["public"]] == [public["id"]]
        assert result["personal"] == []
        with_auth = await service.list_ontologies_data(42, model_names=[self.model.name])
        assert [o["id"] for o in with_auth["personal"]] == [personal["id"]]
        with patch.dict(os.environ, {"AT_ONTOLOGY_QUESTIONS_DEFAULT_MODELS": self.model.name}):
            default_result = await service.list_ontologies_data(None)
        assert [o["id"] for o in default_result["public"]] == [public["id"]]

    async def test_tree_contains_questions_count(self):
        ontology = await structure_service.create_ontology(
            {"name": "TreeCourse", "ontology_model_id": str(self.model.id), "is_public": True}, user_id=None
        )
        section = await structure_service.create_element(
            ontology["id"], {"type": "section", "label": "Section"}, user_id=1
        )
        topic = await structure_service.create_element(
            ontology["id"], {"type": "topic", "label": "Topic", "parent_id": section["id"]}, user_id=1
        )
        topic_vertex = await Vertex.objects.aget(pk=topic["id"])
        course_element_type = await VertexType.objects.aget(
            ontology_model=self.model, name="CourceDiscipline.vertex_types.CourseElement"
        )
        question_definition = await VertexTypePropertyDefinition.objects.aget(
            vertex_type=course_element_type, name="questions"
        )
        valid_question = {
            "question": "Q1",
            "difficulty": 1,
            "answers": [
                {"answer": "A", "correct": True},
                {"answer": "B", "correct": False},
            ],
        }
        malformed_question = {"question": 123, "difficulty": 9, "answers": "bad"}
        await VertexPropertyAssignment.objects.acreate(
            vertex=topic_vertex, definition=question_definition, value=valid_question
        )
        await VertexPropertyAssignment.objects.acreate(
            vertex=topic_vertex, definition=question_definition, value=malformed_question
        )
        data = await service.get_ontology_tree(ontology["id"], user_id=None)
        nodes = {}

        def walk(items):
            for item in items:
                nodes[item["label"]] = item
                walk(item.get("children", []))

        walk(data["tree"])
        assert nodes["Section"]["questions_count"] == 0
        assert nodes["Topic"]["questions_count"] == 2

    async def test_tree_personal_access_404_for_anonymous_and_other(self):
        secret = await structure_service.create_ontology(
            {"name": "Secret", "ontology_model_id": str(self.model.id), "is_public": False}, user_id=42
        )
        with self.assertRaises(NotFound):
            await service.get_ontology_tree(secret["id"], user_id=None)
        with self.assertRaises(NotFound):
            await service.get_ontology_tree(secret["id"], user_id=7)
        data = await service.get_ontology_tree(secret["id"], user_id=42)
        assert data["ontology"]["id"] == secret["id"]
