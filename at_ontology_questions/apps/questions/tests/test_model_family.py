import uuid

from django.test import TestCase
from rest_framework.exceptions import NotFound

from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology.models import VertexPropertyAssignment
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_questions.apps.questions import service
from at_ontology_questions.apps.questions.tests.helpers import load_test_models

QUESTION_PAYLOAD = {
    "question": "Question from imported type",
    "difficulty": 2,
    "answers": [
        {"answer": "Correct", "correct": True},
        {"answer": "Wrong", "correct": False},
    ],
}


class ModelFamilyQuestionsTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.old_model = load_test_models()
        cls.child_model = OntologyModel.objects.create(
            name="questions-family-child-model"
        )
        cls.child_model.imports.add(cls.model)

    async def _create_course(self, name=None):
        name = name or f"questions-family-course-{uuid.uuid4().hex[:8]}"
        ontology = await structure_service.create_ontology(
            {
                "name": name,
                "ontology_model_id": str(self.child_model.id),
                "is_public": True,
            },
            user_id=None,
        )
        section = await structure_service.create_element(
            ontology["id"], {"type": "section", "label": "Section"}, user_id=1
        )
        return ontology, section

    async def test_question_crud_for_type_from_imported_model(self):
        ontology, section = await self._create_course()
        context = await service.resolve_element_context(
            ontology["id"], section["id"], user_id=None
        )
        assert context.ontology_model.id == self.child_model.id
        assert context.question_definition is not None

        created = await service.create_question(
            ontology["id"], section["id"], QUESTION_PAYLOAD, user_id=None
        )
        assert created["question"] == QUESTION_PAYLOAD["question"]

        listed = await service.list_questions(
            ontology["id"], section["id"], user_id=None
        )
        assert [item["id"] for item in listed] == [created["id"]]

        updated = await service.update_question(
            ontology["id"],
            section["id"],
            created["id"],
            {"question": "Updated question"},
            user_id=None,
        )
        assert updated["question"] == "Updated question"

        tree = await service.get_ontology_tree(ontology["id"], user_id=None)
        assert tree["tree"][0]["questions_count"] == 1

        ontology_questions = await service.list_ontology_questions(
            ontology["id"], user_id=None
        )
        assert [item["id"] for item in ontology_questions] == [created["id"]]

        await service.delete_question(
            ontology["id"], section["id"], created["id"], user_id=None
        )
        assert await service.list_questions(
            ontology["id"], section["id"], user_id=None
        ) == []

    async def test_list_ontology_questions_excludes_foreign_model_type(self):
        ontology, section = await self._create_course()
        context = await service.resolve_element_context(
            ontology["id"], section["id"], user_id=None
        )
        created = await service.create_question(
            ontology["id"], section["id"], QUESTION_PAYLOAD, user_id=None
        )

        foreign_model = await OntologyModel.objects.acreate(
            name=f"questions-foreign-model-{uuid.uuid4().hex[:8]}"
        )
        foreign_type = await VertexType.objects.acreate(
            ontology_model=foreign_model,
            name="CourceDiscipline.vertex_types.Section",
        )
        foreign_vertex = await Vertex.objects.acreate(
            ontology_id=ontology["id"],
            type=foreign_type,
            name="foreign-day-vertex",
        )
        await VertexPropertyAssignment.objects.acreate(
            vertex=foreign_vertex,
            definition=context.question_definition,
            value=QUESTION_PAYLOAD,
        )

        ontology_questions = await service.list_ontology_questions(
            ontology["id"], user_id=None
        )
        assert [item["id"] for item in ontology_questions] == [created["id"]]

    async def test_resolve_context_404_for_foreign_type_vertex(self):
        ontology, _section = await self._create_course()
        foreign_model = await OntologyModel.objects.acreate(
            name=f"questions-foreign-model-{uuid.uuid4().hex[:8]}"
        )
        foreign_type = await VertexType.objects.acreate(
            ontology_model=foreign_model,
            name="CourceDiscipline.vertex_types.Section",
        )
        foreign_vertex = await Vertex.objects.acreate(
            ontology_id=ontology["id"],
            type=foreign_type,
            name="foreign-context-vertex",
        )
        with self.assertRaises(NotFound):
            await service.resolve_element_context(
                ontology["id"], str(foreign_vertex.id), user_id=None
            )
