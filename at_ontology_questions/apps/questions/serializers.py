from collections.abc import Mapping

from adrf import fields
from adrf import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.fields import empty
from rest_framework.fields import SkipField

from at_ontology.apps.ontology.models import VertexPropertyAssignment
from at_ontology_questions.apps.questions import service


class AsyncUUIDField(fields.UUIDField):
    async def ato_internal_value(self, data):
        return self.to_internal_value(data)

    async def ato_representation(self, value):
        return self.to_representation(value)


class OptionalListField(fields.ListField):
    async def arun_validation(self, data=empty):
        if data is empty:
            if getattr(self.root, "partial", False):
                raise SkipField()
            if self.required:
                self.fail("required")
            return None
        return await super().arun_validation(data)


class QuestionSerializer(serializers.ModelSerializer):
    id = AsyncUUIDField(read_only=True)
    question = fields.CharField(max_length=10000)
    difficulty = fields.IntegerField(min_value=1, max_value=3)
    answers = OptionalListField(child=fields.DictField(), allow_empty=False)
    bush = fields.CharField(required=False, allow_null=True, allow_blank=True)

    class Meta:
        model = VertexPropertyAssignment
        fields = ("id", "question", "difficulty", "answers", "bush")

    def validate_question(self, value):
        stripped = value.strip()
        if not stripped:
            raise ValidationError("Текст вопроса не должен быть пустым")
        return stripped

    def validate_difficulty(self, value):
        raw = self.initial_data.get("difficulty") if isinstance(self.initial_data, Mapping) else None
        if raw is not None and (isinstance(raw, bool) or not isinstance(raw, int)):
            raise ValidationError("Сложность должна быть целым числом от 1 до 3")
        if not 1 <= value <= 3:
            raise ValidationError("Сложность должна быть целым числом от 1 до 3")
        return value

    def validate_answers(self, value):
        if not isinstance(value, list) or len(value) < 2:
            raise ValidationError("Требуется не менее двух вариантов ответа")
        cleaned = []
        for item in value:
            if not isinstance(item, dict):
                raise ValidationError("Некорректный формат вариантов ответа")
            answer = item.get("answer")
            correct = item.get("correct")
            if not isinstance(answer, str) or not answer.strip():
                raise ValidationError("Текст каждого ответа не должен быть пустым")
            if not isinstance(correct, bool):
                raise ValidationError("Признак корректности ответа должен быть логическим")
            cleaned.append({"answer": answer.strip(), "correct": correct})
        if not any(item["correct"] for item in cleaned) or not any(not item["correct"] for item in cleaned):
            raise ValidationError("Нужен минимум один правильный и один неправильный ответ")
        return cleaned

    def validate_bush(self, value):
        if value is not None and not isinstance(value, str):
            raise ValidationError("Поле bush должно быть строкой")
        return value

    def _user_id(self):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            return int(user.pk)
        return None

    async def ato_representation(self, instance):
        return {"id": str(instance.id), **service.normalize_question_value(instance.value)}

    async def acreate(self, validated_data):
        payload = {
            field: validated_data[field]
            for field in ("question", "difficulty", "answers", "bush")
            if field in validated_data
        }
        result = await service.create_question(
            str(self.context.get("ontology_id")),
            str(self.context.get("element_id")),
            payload,
            user_id=self._user_id(),
        )
        return await service.get_assignment_by_id(result["id"])

    async def aupdate(self, instance, validated_data):
        payload = {
            field: validated_data[field]
            for field in ("question", "difficulty", "answers", "bush")
            if field in validated_data
        }
        result = await service.update_question(
            str(self.context.get("ontology_id")),
            str(self.context.get("element_id")),
            str(instance.pk),
            payload,
            user_id=self._user_id(),
        )
        return await service.get_assignment_by_id(result["id"])
