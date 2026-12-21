from django.test import TestCase
from rest_framework.test import APIClient

from at_ontology.apps.ontology.models import VertexPropertyAssignment
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology.apps.ontology_model.models import VertexTypePropertyDefinition
from at_ontology_questions.apps.questions.tests.helpers import auth_as
from at_ontology_questions.apps.questions.tests.helpers import create_test_element
from at_ontology_questions.apps.questions.tests.helpers import create_test_ontology
from at_ontology_questions.apps.questions.tests.helpers import load_test_models

QUESTION_PAYLOAD = {
    "question": "Question text",
    "difficulty": 2,
    "answers": [
        {"answer": "Correct", "correct": True},
        {"answer": "Wrong", "correct": False},
    ],
}


class APITestCase(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.old_model = load_test_models()

    def setUp(self):
        self.client = APIClient()
        self.ontology = create_test_ontology("ApiCourse")
        self.topic = create_test_element(self.ontology["id"], "topic", "Topic", user_id=1)

    def test_models_and_ontologies_listing_and_tree(self):
        response = self.client.get("/api/ontology-models/?compatible=true")
        assert response.status_code == 200
        assert [item["name"] for item in response.json()] == [self.model.name]
        personal = create_test_ontology("ApiPersonal", user_id=42, is_public=False)
        response = self.client.get(f"/api/ontologies/?models={self.model.name}")
        assert response.status_code == 200
        body = response.json()
        assert [item["id"] for item in body["public"]] == [self.ontology["id"]]
        assert body["personal"] == []
        with auth_as(42):
            response = self.client.get(
                f"/api/ontologies/?models={self.model.name}", HTTP_AUTHORIZATION="Token tok"
            )
        assert [item["id"] for item in response.json()["personal"]] == [personal["id"]]
        response = self.client.get(f"/api/ontologies/{self.ontology['id']}/tree/")
        assert response.status_code == 200
        assert response.json()["tree"][0]["questions_count"] == 0
        detail = self.client.get(f"/api/ontologies/{self.ontology['id']}/")
        assert detail.status_code == 200 and detail.json()["id"] == self.ontology["id"]

    def test_questions_crud_and_order(self):
        url = f"/api/ontologies/{self.ontology['id']}/elements/{self.topic['id']}/questions/"
        created = []
        for question in ("Z", "A", "M"):
            response = self.client.post(
                url, {**QUESTION_PAYLOAD, "question": question}, format="json"
            )
            assert response.status_code == 201, response.content
            body = response.json()
            assert set(body) == {"id", "question", "difficulty", "answers", "bush"}
            assert body["question"] == question
            created.append(body)

        response = self.client.get(url)
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [item["id"] for item in created]
        assert [item["question"] for item in response.json()] == ["Z", "A", "M"]

        detail_url = f"{url}{created[0]['id']}/"
        assert self.client.get(detail_url).json()["question"] == "Z"
        response = self.client.patch(detail_url, {"question": "Z2", "difficulty": 3}, format="json")
        assert response.status_code == 200, response.content
        assert response.json()["question"] == "Z2" and response.json()["difficulty"] == 3
        response = self.client.get(url)
        assert [item["id"] for item in response.json()] == [item["id"] for item in created]

        response = self.client.delete(detail_url)
        assert response.status_code == 204
        assert VertexPropertyAssignment.objects.filter(pk=created[0]["id"]).exists() is False
        assert self.client.get(detail_url).status_code == 404
        assert self.client.get(f"{url}not-a-uuid/").status_code == 404

        response = self.client.get(f"/api/ontologies/{self.ontology['id']}/tree/")
        assert response.json()["tree"][0]["questions_count"] == 2

    def test_ontology_questions_endpoint_lists_all_questions_with_element_id(self):
        section = create_test_element(self.ontology["id"], "section", "Section", user_id=1)
        section_url = (
            f"/api/ontologies/{self.ontology['id']}/elements/{section['id']}/questions/"
        )
        topic_url = (
            f"/api/ontologies/{self.ontology['id']}/elements/{self.topic['id']}/questions/"
        )
        first = self.client.post(
            topic_url, {**QUESTION_PAYLOAD, "question": "First Topic Question"}, format="json"
        ).json()
        second = self.client.post(
            topic_url, {**QUESTION_PAYLOAD, "question": "Second Topic Question"}, format="json"
        ).json()
        section_question = self.client.post(
            section_url, {**QUESTION_PAYLOAD, "question": "Section Question"}, format="json"
        ).json()

        response = self.client.get(f"/api/ontologies/{self.ontology['id']}/questions/")
        assert response.status_code == 200
        body = response.json()
        assert {item["id"] for item in body} == {
            first["id"],
            second["id"],
            section_question["id"],
        }
        topic_items = [item for item in body if item["element_id"] == self.topic["id"]]
        assert [item["id"] for item in topic_items] == [first["id"], second["id"]]
        assert all("element_id" in item for item in body)
        section_items = [item for item in body if item["element_id"] == section["id"]]
        assert [item["id"] for item in section_items] == [section_question["id"]]

    def test_questions_validation_errors(self):
        url = f"/api/ontologies/{self.ontology['id']}/elements/{self.topic['id']}/questions/"
        invalid_payloads = [
            {**QUESTION_PAYLOAD, "question": "   "},
            {**QUESTION_PAYLOAD, "difficulty": 4},
            {**QUESTION_PAYLOAD, "difficulty": True},
            {**QUESTION_PAYLOAD, "answers": [{"answer": "Only", "correct": True}]},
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
        ]
        for payload in invalid_payloads:
            response = self.client.post(url, payload, format="json")
            assert response.status_code == 400, (payload, response.content)

        created = self.client.post(url, QUESTION_PAYLOAD, format="json").json()
        detail_url = f"{url}{created['id']}/"
        assert self.client.patch(detail_url, {"difficulty": 9}, format="json").status_code == 400
        multi_correct = {
            "answers": [
                {"answer": "A", "correct": True},
                {"answer": "B", "correct": True},
                {"answer": "C", "correct": False},
            ]
        }
        response = self.client.patch(detail_url, multi_correct, format="json")
        assert response.status_code == 200
        assert len(response.json()["answers"]) == 3

    def test_conflict_and_not_found_cases(self):
        course_element_type = VertexType.objects.get(
            ontology_model=self.model, name="CourceDiscipline.vertex_types.CourseElement"
        )
        definition = VertexTypePropertyDefinition.objects.get(
            vertex_type=course_element_type, name="questions"
        )
        definition.allows_multiple = False
        definition.save(update_fields=["allows_multiple"])
        response = self.client.post(
            f"/api/ontologies/{self.ontology['id']}/elements/{self.topic['id']}/questions/",
            QUESTION_PAYLOAD,
            format="json",
        )
        assert response.status_code == 409, response.content
        definition.allows_multiple = True
        definition.save(update_fields=["allows_multiple"])

        other_ontology = create_test_ontology("OtherApiCourse")
        other_element = create_test_element(other_ontology["id"], "topic", "OtherTopic", user_id=1)
        response = self.client.post(
            f"/api/ontologies/{self.ontology['id']}/elements/{other_element['id']}/questions/",
            QUESTION_PAYLOAD,
            format="json",
        )
        assert response.status_code == 404
        assert (
            self.client.get(
                f"/api/ontologies/{self.ontology['id']}/elements/{other_element['id']}/questions/"
            ).status_code
            == 404
        )

    def test_schema_endpoints(self):
        assert self.client.get("/api/schema/").status_code == 200
        assert self.client.get("/api/swagger/").status_code == 200
        assert self.client.get("/api/redoc/").status_code == 200
