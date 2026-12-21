from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError
from django.test import TestCase

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology.models import VertexPropertyAssignment
from at_ontology.apps.ontology_model.models import DataType
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology.apps.ontology_model.models import VertexTypePropertyDefinition
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_structure.apps.course_structure.exceptions import Conflict
from at_ontology_structure.apps.course_structure.models import OntologyModelSettings
from at_ontology_questions.apps.questions import service
from at_ontology_questions.apps.questions.tests.helpers import load_test_models

QUESTION_PAYLOAD = {
    "question": "Question text",
    "difficulty": 2,
    "answers": [
        {"answer": "Correct", "correct": True},
        {"answer": "Wrong", "correct": False},
    ],
}


class QuestionServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.old_model = load_test_models()

    async def _create_ontology(self, name, *, user_id=None, is_public=True, model=None):
        return await structure_service.create_ontology(
            {
                "name": name,
                "ontology_model_id": str((model or self.model).id),
                "is_public": is_public,
            },
            user_id=user_id,
        )

    async def _element(self, ontology_id, type_code="section", label=None, parent_id=None, user_id=1):
        return await structure_service.create_element(
            ontology_id,
            {"type": type_code, "label": label or type_code, "parent_id": parent_id},
            user_id=user_id,
        )

    async def test_create_list_get_update_delete_all_roles_and_order(self):
        ontology = await self._create_ontology("RolesCourse")
        elements = {}
        for type_code in ("section", "subsection", "topic", "subtopic"):
            elements[type_code] = await self._element(
                ontology["id"], type_code, f"{type_code}-label", user_id=1
            )
        created_by_type = {}
        for type_code, element in elements.items():
            created = await service.create_question(
                ontology["id"], element["id"], {**QUESTION_PAYLOAD, "question": f"Q-{type_code}"}, user_id=None
            )
            created_by_type[type_code] = created
            assert created["question"] == f"Q-{type_code}"
            assert set(created) == {"id", "question", "difficulty", "answers", "bush"}
            assert created["bush"] is None

        topic_id = elements["topic"]["id"]
        first = await service.create_question(ontology["id"], topic_id, {**QUESTION_PAYLOAD, "question": "Z"}, None)
        second = await service.create_question(ontology["id"], topic_id, {**QUESTION_PAYLOAD, "question": "A"}, None)
        third = await service.create_question(ontology["id"], topic_id, {**QUESTION_PAYLOAD, "question": "M"}, None)
        listed = await service.list_questions(ontology["id"], topic_id, user_id=None)
        assert [item["id"] for item in listed][-3:] == [first["id"], second["id"], third["id"]]
        assert [item["question"] for item in listed][-3:] == ["Z", "A", "M"]

        got = await service.get_question(ontology["id"], topic_id, first["id"], user_id=None)
        assert got["id"] == first["id"] and got["question"] == "Z"

        updated = await service.update_question(
            ontology["id"], topic_id, first["id"], {"question": "Z2", "difficulty": 3}, user_id=None
        )
        assert updated["question"] == "Z2" and updated["difficulty"] == 3
        listed = await service.list_questions(ontology["id"], topic_id, user_id=None)
        assert [item["id"] for item in listed][-3:] == [first["id"], second["id"], third["id"]]

        await service.delete_question(ontology["id"], topic_id, second["id"], user_id=None)
        listed = await service.list_questions(ontology["id"], topic_id, user_id=None)
        assert [item["id"] for item in listed][-2:] == [first["id"], third["id"]]
        await service.delete_question(ontology["id"], topic_id, first["id"], user_id=None)
        await service.delete_question(ontology["id"], topic_id, third["id"], user_id=None)
        await service.delete_question(
            ontology["id"], topic_id, created_by_type["topic"]["id"], user_id=None
        )
        assert await service.list_questions(ontology["id"], topic_id, user_id=None) == []

    async def test_validation_boundaries(self):
        ontology = await self._create_ontology("ValidationCourse")
        element = await self._element(ontology["id"], "topic", "Topic", user_id=1)
        multi_correct = {
            "question": "Multi",
            "difficulty": 1,
            "answers": [
                {"answer": "A", "correct": True},
                {"answer": "B", "correct": True},
                {"answer": "C", "correct": False},
            ],
        }
        created = await service.create_question(ontology["id"], element["id"], multi_correct, user_id=None)
        assert created["answers"] == multi_correct["answers"]

        invalid_payloads = [
            {**QUESTION_PAYLOAD, "question": ""},
            {**QUESTION_PAYLOAD, "question": "   "},
            {**QUESTION_PAYLOAD, "difficulty": 0},
            {**QUESTION_PAYLOAD, "difficulty": 4},
            {**QUESTION_PAYLOAD, "difficulty": "2"},
            {**QUESTION_PAYLOAD, "difficulty": True},
            {**QUESTION_PAYLOAD, "difficulty": 2.5},
            {**QUESTION_PAYLOAD, "answers": []},
            {**QUESTION_PAYLOAD, "answers": [{"answer": "only", "correct": True}]},
            {
                **QUESTION_PAYLOAD,
                "answers": [
                    {"answer": "A", "correct": True},
                    {"answer": "B", "correct": True},
                ],
            },
            {
                **QUESTION_PAYLOAD,
                "answers": [
                    {"answer": "A", "correct": False},
                    {"answer": "B", "correct": False},
                ],
            },
            {
                **QUESTION_PAYLOAD,
                "answers": [
                    {"answer": "", "correct": True},
                    {"answer": "B", "correct": False},
                ],
            },
            {
                **QUESTION_PAYLOAD,
                "answers": [
                    {"answer": "A", "correct": 1},
                    {"answer": "B", "correct": False},
                ],
            },
        ]
        for payload in invalid_payloads:
            with self.assertRaises(ValidationError):
                await service.create_question(ontology["id"], element["id"], payload, user_id=None)

        updated = await service.update_question(
            ontology["id"], element["id"], created["id"], {"difficulty": 3}, user_id=None
        )
        assert updated["difficulty"] == 3
        with self.assertRaises(ValidationError):
            await service.update_question(
                ontology["id"], element["id"], created["id"], {"difficulty": 5}, user_id=None
            )
        with self.assertRaises(ValidationError):
            await service.update_question(
                ontology["id"],
                element["id"],
                created["id"],
                {"answers": [{"answer": "A", "correct": True}, {"answer": "B", "correct": True}]},
                user_id=None,
            )

    async def test_bush_preserved_on_patch_and_order_preserved(self):
        ontology = await self._create_ontology("BushCourse")
        element = await self._element(ontology["id"], "topic", "Topic", user_id=1)
        first = await service.create_question(
            ontology["id"],
            element["id"],
            {**QUESTION_PAYLOAD, "question": "First", "bush": "branch"},
            user_id=None,
        )
        second = await service.create_question(
            ontology["id"], element["id"], {**QUESTION_PAYLOAD, "question": "Second"}, user_id=None
        )
        assert first["bush"] == "branch"
        updated = await service.update_question(
            ontology["id"], element["id"], first["id"], {"difficulty": 1}, user_id=None
        )
        assert updated["bush"] == "branch"
        listed = await service.list_questions(ontology["id"], element["id"], user_id=None)
        assert [item["id"] for item in listed] == [first["id"], second["id"]]

    async def test_legacy_malformed_normalization_repair_and_count(self):
        ontology = await self._create_ontology("LegacyCourse")
        element = await self._element(ontology["id"], "topic", "Topic", user_id=1)
        vertex = await Vertex.objects.aget(pk=element["id"])
        course_element_type = await VertexType.objects.aget(
            ontology_model=self.model, name="CourceDiscipline.vertex_types.CourseElement"
        )
        definition = await VertexTypePropertyDefinition.objects.aget(
            vertex_type=course_element_type, name="questions"
        )
        malformed = await VertexPropertyAssignment.objects.acreate(
            vertex=vertex,
            definition=definition,
            value={"question": 123, "difficulty": 9, "answers": "bad"},
        )
        empty = await VertexPropertyAssignment.objects.acreate(vertex=vertex, definition=definition, value={})
        listed = await service.list_questions(ontology["id"], element["id"], user_id=None)
        by_id = {item["id"]: item for item in listed}
        assert by_id[str(malformed.id)] == {
            "id": str(malformed.id),
            "question": "",
            "difficulty": None,
            "answers": [],
            "bush": None,
        }
        assert by_id[str(empty.id)]["difficulty"] is None
        tree = await service.get_ontology_tree(ontology["id"], user_id=None)
        assert tree["tree"][0]["questions_count"] == 2

        with self.assertRaises(ValidationError):
            await service.update_question(
                ontology["id"], element["id"], str(malformed.id), {"difficulty": 2}, user_id=None
            )
        repaired = await service.update_question(
            ontology["id"], element["id"], str(malformed.id), QUESTION_PAYLOAD, user_id=None
        )
        assert repaired["question"] == QUESTION_PAYLOAD["question"]
        assert repaired["difficulty"] == 2

    async def test_configured_property_name_per_role_and_inheritance(self):
        ontology = await self._create_ontology("SettingsCourse")
        section = await self._element(ontology["id"], "section", "Section", user_id=1)
        topic = await self._element(ontology["id"], "topic", "Topic", user_id=1)
        course_element_type = await VertexType.objects.aget(
            ontology_model=self.model, name="CourceDiscipline.vertex_types.CourseElement"
        )
        question_type = await DataType.objects.aget(
            ontology_model=self.model, name="CourceDiscipline.data_types.Question"
        )
        await VertexTypePropertyDefinition.objects.acreate(
            vertex_type=course_element_type,
            name="custom_questions",
            type=question_type,
            allows_multiple=True,
        )
        await OntologyModelSettings.objects.acreate(
            ontology_model_name=self.model.name,
            topic_question_field_name="custom_questions",
        )
        created = await service.create_question(
            ontology["id"], topic["id"], {**QUESTION_PAYLOAD, "question": "Custom"}, user_id=None
        )
        listed = await service.list_questions(ontology["id"], topic["id"], user_id=None)
        assert [item["id"] for item in listed] == [created["id"]]
        definition = await VertexTypePropertyDefinition.objects.aget(
            vertex_type=course_element_type, name="custom_questions"
        )
        assignment = await VertexPropertyAssignment.objects.aget(pk=created["id"])
        assert assignment.definition_id == definition.id

        section_created = await service.create_question(
            ontology["id"], section["id"], {**QUESTION_PAYLOAD, "question": "Default"}, user_id=None
        )
        section_assignment = await VertexPropertyAssignment.objects.aget(pk=section_created["id"])
        default_definition = await VertexTypePropertyDefinition.objects.aget(
            vertex_type=course_element_type, name="questions"
        )
        assert section_assignment.definition_id == default_definition.id

    async def test_conflict_cases_no_compatible_model_and_bad_question_property(self):
        ontology = await self._create_ontology("BadModelCourse")
        element = await self._element(ontology["id"], "topic", "Topic", user_id=1)
        old_ontology = await Ontology.objects.acreate(name="OldOnly", user_id=None)
        await old_ontology.imports.aadd(self.old_model)
        with self.assertRaises(Conflict):
            await service.create_question(old_ontology.id, element["id"], QUESTION_PAYLOAD, user_id=None)
        with self.assertRaises(Conflict):
            await service.list_questions(old_ontology.id, element["id"], user_id=None)

        course_element_type = await VertexType.objects.aget(
            ontology_model=self.model, name="CourceDiscipline.vertex_types.CourseElement"
        )
        definition = await VertexTypePropertyDefinition.objects.aget(
            vertex_type=course_element_type, name="questions"
        )
        definition.allows_multiple = False
        await definition.asave(update_fields=["allows_multiple"])
        with self.assertRaises(Conflict):
            await service.create_question(ontology["id"], element["id"], QUESTION_PAYLOAD, user_id=None)
        definition.allows_multiple = True
        string_type = await DataType.objects.aget(name="ATOntology.data_types.String")
        definition.type = string_type
        await definition.asave(update_fields=["type", "allows_multiple"])
        with self.assertRaises(Conflict):
            await service.create_question(ontology["id"], element["id"], QUESTION_PAYLOAD, user_id=None)
        definition.type = await DataType.objects.aget(
            ontology_model=self.model, name="CourceDiscipline.data_types.Question"
        )
        await definition.asave(update_fields=["type"])

        other_ontology = await self._create_ontology("OtherCourse")
        other_element = await self._element(other_ontology["id"], "topic", "OtherTopic", user_id=1)
        with self.assertRaises(NotFound):
            await service.create_question(
                ontology["id"], other_element["id"], QUESTION_PAYLOAD, user_id=None
            )
        question = await service.create_question(
            ontology["id"], element["id"], QUESTION_PAYLOAD, user_id=None
        )
        with self.assertRaises(NotFound):
            await service.get_question(ontology["id"], other_element["id"], question["id"], user_id=None)
        with self.assertRaises(NotFound):
            await service.get_question(ontology["id"], element["id"], "not-a-uuid", user_id=None)
        with self.assertRaises(NotFound):
            await service.get_question(ontology["id"], "not-a-uuid", question["id"], user_id=None)

        competence_type = await VertexType.objects.aget(
            ontology_model=self.model, name="CourceDiscipline.vertex_types.Competence"
        )
        competence = await Vertex.objects.acreate(
            ontology=await Ontology.objects.aget(pk=ontology["id"]),
            type=competence_type,
            name="Competence1",
            label="Competence1",
        )
        with self.assertRaises(NotFound):
            await service.list_questions(ontology["id"], str(competence.id), user_id=None)

    async def test_access_rules_service(self):
        public = await self._create_ontology("PublicCourse", is_public=True)
        public_element = await self._element(public["id"], "topic", "PublicTopic", user_id=1)
        question = await service.create_question(
            public["id"], public_element["id"], QUESTION_PAYLOAD, user_id=None
        )
        assert (await service.list_questions(public["id"], public_element["id"], user_id=None))[0]["id"] == question["id"]
        updated = await service.update_question(
            public["id"], public_element["id"], question["id"], {"difficulty": 1}, user_id=None
        )
        assert updated["difficulty"] == 1
        await service.delete_question(public["id"], public_element["id"], question["id"], user_id=None)

        secret = await self._create_ontology("SecretCourse", user_id=42, is_public=False)
        secret_element = await self._element(secret["id"], "topic", "SecretTopic", user_id=42)
        with self.assertRaises(NotFound):
            await service.list_questions(secret["id"], secret_element["id"], user_id=None)
        with self.assertRaises(NotFound):
            await service.get_question(secret["id"], secret_element["id"], question["id"], user_id=7)
        with self.assertRaises(NotAuthenticated):
            await service.create_question(secret["id"], secret_element["id"], QUESTION_PAYLOAD, user_id=None)
        with self.assertRaises(NotFound):
            await service.create_question(secret["id"], secret_element["id"], QUESTION_PAYLOAD, user_id=7)
        created = await service.create_question(
            secret["id"], secret_element["id"], QUESTION_PAYLOAD, user_id=42
        )
        with self.assertRaises(NotFound):
            await service.update_question(
                secret["id"], secret_element["id"], created["id"], {"difficulty": 1}, user_id=7
            )
        updated = await service.update_question(
            secret["id"], secret_element["id"], created["id"], {"difficulty": 1}, user_id=42
        )
        assert updated["difficulty"] == 1
        await service.delete_question(secret["id"], secret_element["id"], created["id"], user_id=42)
        assert await service.list_questions(secret["id"], secret_element["id"], user_id=42) == []

    async def test_cyclic_derived_from_does_not_loop(self):
        cyclic_a = await VertexType.objects.acreate(ontology_model=self.model, name="CyclicA")
        cyclic_b = await VertexType.objects.acreate(ontology_model=self.model, name="CyclicB")
        cyclic_a.derived_from = cyclic_b
        await cyclic_a.asave(update_fields=["derived_from"])
        cyclic_b.derived_from = cyclic_a
        await cyclic_b.asave(update_fields=["derived_from"])
        assert await service._find_property_definition(cyclic_a, "missing") is None

        data_a = await DataType.objects.acreate(ontology_model=self.model, name="CycleDataTypeA")
        data_b = await DataType.objects.acreate(ontology_model=self.model, name="CycleDataTypeB")
        data_a.derived_from = data_b
        await data_a.asave(update_fields=["derived_from"])
        data_b.derived_from = data_a
        await data_b.asave(update_fields=["derived_from"])
        assert await service._is_question_data_type(data_a) is False
