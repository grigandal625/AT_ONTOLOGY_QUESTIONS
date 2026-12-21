from django.test import SimpleTestCase

from at_ontology_questions.base_server.db_router import DBRouter


class ScaffoldTest(SimpleTestCase):
    def test_router_routes_three_databases(self):
        router = DBRouter()

        def model(app_label):
            return type("M", (), {"_meta": type("Meta", (), {"app_label": app_label})})()

        assert router.db_for_read(model("ontology")) == "ontology"
        assert router.db_for_read(model("ontology_model")) == "ontology"
        assert router.db_for_read(model("course_structure")) == "structure"
        assert router.db_for_read(model("auth")) is None
        assert router.allow_migrate("ontology", "ontology") is True
        assert router.allow_migrate("default", "ontology") is False
        assert router.allow_migrate("structure", "course_structure") is True
        assert router.allow_migrate("default", "course_structure") is False
        assert router.allow_migrate("default", "auth") is True
        assert router.allow_migrate("ontology", "auth") is False
