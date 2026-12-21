from unittest.mock import AsyncMock
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient

from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable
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


class APIAuthTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def setUp(self):
        self.client = APIClient()
        self.public = create_test_ontology("AuthPublic")
        self.public_topic = create_test_element(self.public["id"], "topic", "PublicTopic", user_id=1)
        self.personal = create_test_ontology("AuthPersonal", user_id=42, is_public=False)
        self.personal_topic = create_test_element(
            self.personal["id"], "topic", "PersonalTopic", user_id=42
        )

    def test_invalid_token_returns_401_and_unavailable_returns_503(self):
        with patch(
            "at_ontology_questions.apps.questions.auth.get_component_from_request",
            return_value=object(),
        ), patch(
            "at_ontology_questions.apps.questions.auth.verify_token_with_component",
            new=AsyncMock(side_effect=AuthenticationFailed("bad")),
        ):
            response = self.client.get("/api/ontologies/", HTTP_AUTHORIZATION="Token bad")
        assert response.status_code == 401
        with patch(
            "at_ontology_questions.apps.questions.auth.get_component_from_request",
            return_value=object(),
        ), patch(
            "at_ontology_questions.apps.questions.auth.verify_token_with_component",
            new=AsyncMock(side_effect=ServiceUnavailable("down")),
        ):
            response = self.client.get("/api/ontologies/", HTTP_AUTHORIZATION="Token tok")
        assert response.status_code == 503

    def test_personal_ontology_access_matrix(self):
        tree_url = f"/api/ontologies/{self.personal['id']}/tree/"
        all_questions_url = f"/api/ontologies/{self.personal['id']}/questions/"
        questions_url = f"/api/ontologies/{self.personal['id']}/elements/{self.personal_topic['id']}/questions/"
        assert self.client.get(tree_url).status_code == 404
        assert self.client.get(all_questions_url).status_code == 404
        assert self.client.get(questions_url).status_code == 404
        assert self.client.post(questions_url, QUESTION_PAYLOAD, format="json").status_code == 401
        with auth_as(7):
            assert self.client.get(tree_url, HTTP_AUTHORIZATION="Token tok").status_code == 404
            assert (
                self.client.get(all_questions_url, HTTP_AUTHORIZATION="Token tok").status_code
                == 404
            )
            assert (
                self.client.get(questions_url, HTTP_AUTHORIZATION="Token tok").status_code == 404
            )
            assert (
                self.client.post(
                    questions_url, QUESTION_PAYLOAD, format="json", HTTP_AUTHORIZATION="Token tok"
                ).status_code
                == 404
            )
            assert (
                self.client.get(f"/api/ontologies/{self.personal['id']}/")
                .status_code
                == 404
            )
        with auth_as(42):
            assert self.client.get(tree_url, HTTP_AUTHORIZATION="Token tok").status_code == 200
            assert (
                self.client.get(all_questions_url, HTTP_AUTHORIZATION="Token tok").status_code
                == 200
            )
            assert (
                self.client.get(questions_url, HTTP_AUTHORIZATION="Token tok").status_code == 200
            )
            response = self.client.post(
                questions_url, QUESTION_PAYLOAD, format="json", HTTP_AUTHORIZATION="Token tok"
            )
            assert response.status_code == 201
            question_id = response.json()["id"]
            detail_url = f"{questions_url}{question_id}/"
            assert (
                self.client.patch(
                    detail_url, {"difficulty": 1}, format="json", HTTP_AUTHORIZATION="Token tok"
                ).status_code
                == 200
            )
            assert (
                self.client.delete(detail_url, HTTP_AUTHORIZATION="Token tok").status_code == 204
            )

    def test_public_ontology_accessible_anonymously(self):
        url = f"/api/ontologies/{self.public['id']}/elements/{self.public_topic['id']}/questions/"
        response = self.client.post(url, QUESTION_PAYLOAD, format="json")
        assert response.status_code == 201
        question_id = response.json()["id"]
        detail_url = f"{url}{question_id}/"
        assert self.client.patch(detail_url, {"difficulty": 3}, format="json").status_code == 200
        assert self.client.delete(detail_url).status_code == 204
