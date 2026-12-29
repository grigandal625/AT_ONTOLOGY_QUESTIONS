import os
import uuid
from dataclasses import dataclass

from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology.models import VertexPropertyAssignment
from at_ontology.apps.ontology_model.family import find_vertex_type_in_family
from at_ontology.apps.ontology_model.models import DataType
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology.apps.ontology_model.models import VertexTypePropertyDefinition
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_structure.apps.course_structure.compatibility import find_course_model_for_ontology
from at_ontology_structure.apps.course_structure.compatibility import get_compatible_models
from at_ontology_structure.apps.course_structure.compatibility import get_effective_settings
from at_ontology_structure.apps.course_structure.enums import CourseElementType
from at_ontology_structure.apps.course_structure.enums import VERTEX_ROLE_QUESTION_FIELD_KEYS
from at_ontology_structure.apps.course_structure.enums import VERTEX_ROLE_SETTINGS_KEYS
from at_ontology_structure.apps.course_structure.exceptions import Conflict

QUESTION_DATA_TYPE_NAME = "CourceDiscipline.data_types.Question"


@dataclass
class ElementContext:
    ontology: Ontology
    ontology_model: OntologyModel
    element: Vertex
    settings: dict
    role: CourseElementType
    question_definition: VertexTypePropertyDefinition


def _parse_uuid(value, field="id"):
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationError({field: "Некорректный идентификатор"}) from exc


def _parse_uuid_or_not_found(value, message):
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise NotFound(message) from exc


async def _get_ontology_or_404(ontology_id) -> Ontology:
    looked_up_id = _parse_uuid_or_not_found(ontology_id, "Онтология не найдена")
    ontology = await Ontology.objects.filter(pk=looked_up_id).afirst()
    if ontology is None:
        raise NotFound("Онтология не найдена")
    return ontology


def _check_read_access(ontology: Ontology, user_id: int | None) -> None:
    if ontology.user_id is not None and ontology.user_id != user_id:
        raise NotFound("Онтология не найдена")


def _check_write_access(ontology: Ontology, user_id: int | None) -> None:
    if ontology.user_id is None:
        return
    if user_id is None:
        raise NotAuthenticated("Требуется авторизация")
    _check_read_access(ontology, user_id)


async def _get_course_model(ontology: Ontology) -> OntologyModel:
    ontology_model = await find_course_model_for_ontology(ontology)
    if ontology_model is None:
        raise Conflict("Для онтологии не найдена совместимая модель")
    return ontology_model


async def _find_property_definition(vertex_type: VertexType, field_name: str):
    visited = set()
    current = vertex_type
    while current is not None and current.pk not in visited:
        visited.add(current.pk)
        definition = (
            await VertexTypePropertyDefinition.objects.filter(
                vertex_type_id=current.pk, name=field_name
            )
            .select_related("type")
            .afirst()
        )
        if definition is not None:
            return definition
        if current.derived_from_id is None:
            break
        current = await VertexType.objects.filter(pk=current.derived_from_id).afirst()
    return None


async def _is_question_data_type(data_type: DataType | None) -> bool:
    if data_type is None:
        return False
    visited = set()
    current = data_type
    while current is not None and current.pk not in visited:
        visited.add(current.pk)
        if current.name == QUESTION_DATA_TYPE_NAME:
            return True
        if current.derived_from_id is None:
            return False
        current = await DataType.objects.filter(pk=current.derived_from_id).afirst()
    return False


async def _question_definition_for_role(ontology_model: OntologyModel, settings: dict, role: CourseElementType):
    vertex_type_name = settings[VERTEX_ROLE_SETTINGS_KEYS[role]]
    vertex_type = await find_vertex_type_in_family(
        ontology_model.id, vertex_type_name
    )
    if vertex_type is None:
        raise Conflict(
            "В модели онтологии или её импортах отсутствует тип вершины: "
            f"{vertex_type_name}"
        )
    field_name = settings[VERTEX_ROLE_QUESTION_FIELD_KEYS[role]]
    definition = await _find_property_definition(vertex_type, field_name)
    if definition is None:
        raise Conflict(f"Свойство вопросов «{field_name}» не настроено для элемента типа {vertex_type_name}")
    if not await _is_question_data_type(definition.type):
        raise Conflict(f"Свойство вопросов «{field_name}» имеет неверный тип данных")
    if not definition.allows_multiple:
        raise Conflict(f"Свойство вопросов «{field_name}» не допускает несколько значений")
    return definition


async def list_models_data() -> list[dict]:
    return await structure_service.list_models_data()


async def list_ontologies_data(user_id: int | None, model_names: list[str] | None = None) -> dict:
    if not model_names:
        env_names = [
            name.strip()
            for name in os.getenv("AT_ONTOLOGY_QUESTIONS_DEFAULT_MODELS", "").split(",")
            if name.strip()
        ]
        if env_names:
            model_names = env_names
        else:
            compatible_models = await get_compatible_models()
            model_names = [ontology_model.name for ontology_model in compatible_models]
    return await structure_service.list_ontologies_data(user_id, model_names=model_names)


async def get_ontology_detail(ontology_id: str, user_id: int | None) -> dict:
    return await structure_service.get_ontology_detail(ontology_id, user_id)


async def _enrich_tree_with_question_counts(data: dict, ontology: Ontology, ontology_model: OntologyModel | None) -> None:
    node_by_id = {}

    def walk(nodes):
        for node in nodes:
            node_by_id[str(node["id"])] = node
            node["questions_count"] = 0
            walk(node.get("children", []))

    walk(data.get("tree", []))
    if not node_by_id or ontology_model is None:
        return

    settings = await get_effective_settings(ontology_model.name)
    vertex_ids = {_parse_uuid_or_not_found(node_id, "Элемент не найден") for node_id in node_by_id}
    role_by_vertex_id = {}
    async for vertex in Vertex.objects.filter(pk__in=vertex_ids).select_related("type"):
        node = node_by_id.get(str(vertex.pk))
        if node is None:
            continue
        try:
            role = CourseElementType(node["type"])
        except ValueError:
            continue
        role_by_vertex_id[vertex.pk] = role

    definitions_by_role = {}
    for role in set(role_by_vertex_id.values()):
        try:
            definitions_by_role[role] = await _question_definition_for_role(ontology_model, settings, role)
        except Conflict:
            definitions_by_role[role] = None

    counts_by_vertex = {}
    for role, definition in definitions_by_role.items():
        if definition is None:
            continue
        role_vertex_ids = [vertex_id for vertex_id, vid_role in role_by_vertex_id.items() if vid_role == role]
        if not role_vertex_ids:
            continue
        async for vertex_id in VertexPropertyAssignment.objects.filter(
            vertex_id__in=role_vertex_ids, definition_id=definition.pk
        ).values_list("vertex_id", flat=True):
            counts_by_vertex[vertex_id] = counts_by_vertex.get(vertex_id, 0) + 1
    for vertex_id, node in node_by_id.items():
        node["questions_count"] = counts_by_vertex.get(_parse_uuid_or_not_found(vertex_id, "Элемент не найден"), 0)


async def get_ontology_tree(ontology_id: str, user_id: int | None) -> dict:
    data = await structure_service.get_ontology_tree(ontology_id, user_id)
    ontology = await _get_ontology_or_404(ontology_id)
    ontology_model = await find_course_model_for_ontology(ontology)
    await _enrich_tree_with_question_counts(data, ontology, ontology_model)
    return data


async def list_ontology_questions(ontology_id, user_id: int | None) -> list[dict]:
    ontology = await _get_ontology_or_404(ontology_id)
    _check_read_access(ontology, user_id)
    ontology_model = await _get_course_model(ontology)
    settings = await get_effective_settings(ontology_model.name)
    role_by_type_id = {}
    definitions_by_role = {}
    for role in CourseElementType:
        vertex_type_name = settings[VERTEX_ROLE_SETTINGS_KEYS[role]]
        vertex_type = await find_vertex_type_in_family(
            ontology_model.id, vertex_type_name
        )
        if vertex_type is None:
            continue
        try:
            definition = await _question_definition_for_role(
                ontology_model, settings, role
            )
        except Conflict:
            continue
        role_by_type_id[vertex_type.id] = role
        definitions_by_role[role] = definition
    if not definitions_by_role:
        return []
    definition_ids = {definition.pk for definition in definitions_by_role.values()}
    result = []
    async for (
        assignment_id,
        vertex_id,
        definition_id,
        value,
        type_id,
    ) in VertexPropertyAssignment.objects.filter(
        vertex__ontology=ontology,
        vertex__type_id__in=set(role_by_type_id),
        definition_id__in=definition_ids,
    ).values_list(
        "id", "vertex_id", "definition_id", "value", "vertex__type_id"
    ):
        role = role_by_type_id.get(type_id)
        definition = definitions_by_role.get(role)
        if definition is None or definition.pk != definition_id:
            continue
        result.append(
            {
                "id": str(assignment_id),
                "element_id": str(vertex_id),
                **normalize_question_value(value),
            }
        )
    return result


def normalize_question_value(value) -> dict:
    if not isinstance(value, dict):
        return {"question": "", "difficulty": None, "answers": [], "bush": None}
    raw_question = value.get("question")
    question = raw_question if isinstance(raw_question, str) else ""
    raw_difficulty = value.get("difficulty")
    difficulty = (
        raw_difficulty
        if isinstance(raw_difficulty, int)
        and not isinstance(raw_difficulty, bool)
        and 1 <= raw_difficulty <= 3
        else None
    )
    raw_answers = value.get("answers")
    answers = []
    if isinstance(raw_answers, list):
        for item in raw_answers:
            if not isinstance(item, dict):
                continue
            answer_text = item.get("answer")
            answers.append(
                {
                    "answer": answer_text if isinstance(answer_text, str) else "",
                    "correct": bool(item.get("correct")),
                }
            )
    raw_bush = value.get("bush")
    bush = raw_bush if isinstance(raw_bush, str) else None
    return {"question": question, "difficulty": difficulty, "answers": answers, "bush": bush}


def validate_question_value(value: dict) -> dict:
    if not isinstance(value, dict):
        raise ValidationError({"value": "Некорректное значение вопроса"})
    errors = {}
    question = value.get("question")
    if not isinstance(question, str) or not question.strip():
        errors["question"] = "Обязательное поле"
    difficulty = value.get("difficulty")
    if not isinstance(difficulty, int) or isinstance(difficulty, bool) or not 1 <= difficulty <= 3:
        errors["difficulty"] = "Сложность должна быть целым числом от 1 до 3"
    answers = value.get("answers")
    cleaned_answers = []
    if not isinstance(answers, list) or len(answers) < 2:
        errors["answers"] = "Требуется не менее двух вариантов ответа"
    else:
        for item in answers:
            if not isinstance(item, dict):
                errors["answers"] = "Некорректный формат вариантов ответа"
                break
            answer_text = item.get("answer")
            correct = item.get("correct")
            if not isinstance(answer_text, str) or not answer_text.strip():
                errors["answers"] = "Текст каждого ответа не должен быть пустым"
                break
            if not isinstance(correct, bool):
                errors["answers"] = "Признак корректности ответа должен быть логическим"
                break
            cleaned_answers.append({"answer": answer_text.strip(), "correct": correct})
        else:
            if not any(item["correct"] for item in cleaned_answers) or not any(
                not item["correct"] for item in cleaned_answers
            ):
                errors["answers"] = "Нужен минимум один правильный и один неправильный ответ"

    cleaned_bush = None
    if "bush" in value and value.get("bush") is not None:
        if not isinstance(value.get("bush"), str):
            errors["bush"] = "Поле bush должно быть строкой"
        else:
            cleaned_bush = value.get("bush")
    if errors:
        raise ValidationError(errors)
    cleaned = {
        "question": question.strip(),
        "difficulty": difficulty,
        "answers": cleaned_answers,
    }
    if cleaned_bush is not None:
        cleaned["bush"] = cleaned_bush
    return cleaned


async def resolve_element_context(
    ontology_id, element_id, user_id: int | None, *, write: bool = False
) -> ElementContext:
    ontology = await _get_ontology_or_404(ontology_id)
    if write:
        _check_write_access(ontology, user_id)
    else:
        _check_read_access(ontology, user_id)
    ontology_model = await _get_course_model(ontology)
    settings = await get_effective_settings(ontology_model.name)
    role_by_type_id = {}
    for role in CourseElementType:
        vertex_type_name = settings[VERTEX_ROLE_SETTINGS_KEYS[role]]
        vertex_type = await find_vertex_type_in_family(
            ontology_model.id, vertex_type_name
        )
        if vertex_type is not None:
            role_by_type_id[vertex_type.id] = role
    element_uuid = _parse_uuid_or_not_found(element_id, "Элемент не найден")
    element = (
        await Vertex.objects.filter(
            pk=element_uuid,
            ontology=ontology,
            type_id__in=set(role_by_type_id),
        )
        .select_related("type", "type__ontology_model", "ontology")
        .afirst()
    )
    if element is None:
        raise NotFound("Элемент не найден")
    role = role_by_type_id[element.type_id]
    question_definition = await _question_definition_for_role(ontology_model, settings, role)
    return ElementContext(
        ontology=ontology,
        ontology_model=ontology_model,
        element=element,
        settings=settings,
        role=role,
        question_definition=question_definition,
    )


def _question_dict(assignment: VertexPropertyAssignment) -> dict:
    return {"id": str(assignment.id), **normalize_question_value(assignment.value)}


async def _get_question_assignment_or_404(
    ctx: ElementContext, question_id
) -> VertexPropertyAssignment:
    question_uuid = _parse_uuid_or_not_found(question_id, "Вопрос не найден")
    assignment = await VertexPropertyAssignment.objects.filter(
        pk=question_uuid,
        vertex_id=ctx.element.pk,
        definition_id=ctx.question_definition.pk,
    ).afirst()
    if assignment is None:
        raise NotFound("Вопрос не найден")
    return assignment


async def get_questions_queryset(ontology_id, element_id, user_id: int | None):
    ctx = await resolve_element_context(ontology_id, element_id, user_id)
    return VertexPropertyAssignment.objects.filter(
        vertex_id=ctx.element.pk, definition_id=ctx.question_definition.pk
    )


async def list_questions(ontology_id, element_id, user_id: int | None) -> list[dict]:
    ctx = await resolve_element_context(ontology_id, element_id, user_id)
    assignments = [
        assignment
        async for assignment in VertexPropertyAssignment.objects.filter(
            vertex_id=ctx.element.pk, definition_id=ctx.question_definition.pk
        )
    ]
    return [_question_dict(assignment) for assignment in assignments]


async def get_question(ontology_id, element_id, question_id, user_id: int | None) -> dict:
    ctx = await resolve_element_context(ontology_id, element_id, user_id)
    assignment = await _get_question_assignment_or_404(ctx, question_id)
    return _question_dict(assignment)


async def create_question(ontology_id, element_id, payload: dict, user_id: int | None) -> dict:
    ctx = await resolve_element_context(ontology_id, element_id, user_id, write=True)
    cleaned = validate_question_value(payload)
    assignment = await VertexPropertyAssignment.objects.acreate(
        vertex_id=ctx.element.pk,
        definition_id=ctx.question_definition.pk,
        value=cleaned,
    )
    return {"id": str(assignment.id), **normalize_question_value(cleaned)}


async def update_question(
    ontology_id, element_id, question_id, payload: dict, user_id: int | None
) -> dict:
    ctx = await resolve_element_context(ontology_id, element_id, user_id, write=True)
    assignment = await _get_question_assignment_or_404(ctx, question_id)
    base = assignment.value if isinstance(assignment.value, dict) else {}
    merged = {**base, **(payload or {})}
    cleaned = validate_question_value(merged)
    assignment.value = cleaned
    await assignment.asave(update_fields=["value"])
    return {"id": str(assignment.id), **normalize_question_value(cleaned)}


async def delete_question(ontology_id, element_id, question_id, user_id: int | None) -> None:
    ctx = await resolve_element_context(ontology_id, element_id, user_id, write=True)
    assignment = await _get_question_assignment_or_404(ctx, question_id)
    await assignment.adelete()


async def get_assignment_by_id(question_id) -> VertexPropertyAssignment:
    question_uuid = _parse_uuid_or_not_found(question_id, "Вопрос не найден")
    assignment = (
        await VertexPropertyAssignment.objects.filter(pk=question_uuid)
        .select_related("vertex", "definition")
        .afirst()
    )
    if assignment is None:
        raise NotFound("Вопрос не найден")
    return assignment
