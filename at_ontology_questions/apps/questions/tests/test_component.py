import asyncio
from unittest.mock import AsyncMock
from unittest.mock import patch

from asgiref.sync import async_to_sync
from at_queue.core.session import ConnectionParameters
from django.test import TransactionTestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound

from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable
from at_ontology_questions.apps.questions import service
from at_ontology_questions.apps.questions.tests.helpers import create_test_element
from at_ontology_questions.apps.questions.tests.helpers import create_test_ontology
from at_ontology_questions.apps.questions.tests.helpers import load_test_models
from at_ontology_questions.core.component import ATOntologyQuestions

QUESTION_PAYLOAD = {
    "question": "Question text",
    "difficulty": 2,
    "answers": [
        {"answer": "Correct", "correct": True},
        {"answer": "Wrong", "correct": False},
    ],
}


class ComponentMethodsTest(TransactionTestCase):
    databases = {"default", "ontology", "structure"}

    def setUp(self):
        self.model, _ = load_test_models()

    def _run(self, coro_fn):
        async def runner():
            component = ATOntologyQuestions(ConnectionParameters())
            return await coro_fn(component)

        return asyncio.run(runner())

    def test_public_methods_without_token(self):
        async def scenario(component):
            models = await component.list_ontology_models()
            assert any(
                model["name"] == "applied-course-discipline-types-v20_12_2026" for model in models
            )
            result = await component.list_ontologies(
                model_names=["applied-course-discipline-types-v20_12_2026"]
            )
            assert result == {"public": [], "personal": []}

        self._run(scenario)

    def test_questions_flow_and_order(self):
        ontology = create_test_ontology("CompPublic")
        topic = create_test_element(ontology["id"], "topic", "Topic", user_id=1)

        async def scenario(component):
            created = []
            for question in ("Z", "A", "M"):
                item = await component.create_question(
                    ontology["id"], topic["id"], {**QUESTION_PAYLOAD, "question": question}
                )
                created.append(item)
            listed = await component.get_course_questions(ontology["id"], topic["id"])
            assert [item["id"] for item in listed] == [item["id"] for item in created]
            assert [item["question"] for item in listed] == ["Z", "A", "M"]
            got = await component.get_question(ontology["id"], topic["id"], created[0]["id"])
            assert got["question"] == "Z"
            updated = await component.update_question(
                ontology["id"], topic["id"], created[0]["id"], {"difficulty": 3}
            )
            assert updated["difficulty"] == 3
            tree = await component.get_course_structure(ontology["id"])
            assert tree[0]["questions_count"] == 3
            await component.delete_question(ontology["id"], topic["id"], created[1]["id"])
            remaining = await component.get_course_questions(ontology["id"], topic["id"])
            assert [item["id"] for item in remaining] == [created[0]["id"], created[2]["id"]]

        self._run(scenario)

    def test_token_is_verified_and_used_for_personal_access(self):
        personal = create_test_ontology("CompPersonal", user_id=42, is_public=False)
        topic = create_test_element(personal["id"], "topic", "Topic", user_id=42)
        question = async_to_sync(service.create_question)(
            personal["id"], topic["id"], QUESTION_PAYLOAD, user_id=42
        )

        async def scenario(component):
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=True)
            ), patch.object(
                component, "exec_external_method", new=AsyncMock(return_value=42)
            ) as exec_mock:
                result = await component.list_ontologies(auth_token="tok")
                assert [item["id"] for item in result["personal"]] == [personal["id"]]
                tree = await component.get_course_structure(personal["id"], auth_token="tok")
                assert tree[0]["questions_count"] == 1
                questions = await component.get_course_questions(
                    personal["id"], topic["id"], auth_token="tok"
                )
                assert [item["id"] for item in questions] == [question["id"]]
                verify_calls = [
                    call
                    for call in exec_mock.await_args_list
                    if call.kwargs.get("methode_name") == "verify_token"
                ]
                assert verify_calls and verify_calls[0].kwargs == {
                    "reciever": "AuthWorker",
                    "methode_name": "verify_token",
                    "method_args": {"token": "tok"},
                }

        self._run(scenario)

    def test_personal_access_failures(self):
        personal = create_test_ontology("CompSecret", user_id=42, is_public=False)
        topic = create_test_element(personal["id"], "topic", "Topic", user_id=42)

        async def scenario(component):
            with self.assertRaises(NotFound):
                await component.get_course_structure(personal["id"])
            with self.assertRaises(NotFound):
                await component.get_course_questions(personal["id"], topic["id"])
            with self.assertRaises(NotAuthenticated):
                await component.create_question(
                    personal["id"], topic["id"], QUESTION_PAYLOAD
                )
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=True)
            ), patch.object(
                component, "exec_external_method", new=AsyncMock(return_value=7)
            ):
                with self.assertRaises(NotFound):
                    await component.get_course_questions(
                        personal["id"], topic["id"], auth_token="tok7"
                    )
                with self.assertRaises(NotFound):
                    await component.create_question(
                        personal["id"], topic["id"], QUESTION_PAYLOAD, auth_token="tok7"
                    )

        self._run(scenario)

    def test_invalid_token_and_unavailable_auth_worker(self):
        async def scenario(component):
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=True)
            ), patch.object(
                component,
                "exec_external_method",
                new=AsyncMock(side_effect=Exception("Invalid token")),
            ):
                with self.assertRaises(AuthenticationFailed):
                    await component.list_ontologies(auth_token="bad")
                with self.assertRaises(AuthenticationFailed):
                    await component.list_ontology_models(auth_token="bad")
            with patch.object(
                component, "check_external_registered", new=AsyncMock(return_value=False)
            ):
                with self.assertRaises(ServiceUnavailable):
                    await component.list_ontologies(auth_token="tok")

        self._run(scenario)
