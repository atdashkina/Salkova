from collections import OrderedDict
from random import Random

from .models import Category, DevelopmentTask, Level, TaskPlanItem, TestSession

CATEGORY_ORDER = [Category.FORMS, Category.COLORS, Category.COUNTING, Category.MEMORY, Category.LOGIC]
CATEGORY_SCORE_FIELDS = {
    Category.FORMS: 'forms_score',
    Category.COLORS: 'colors_score',
    Category.COUNTING: 'counting_score',
    Category.MEMORY: 'memory_score',
    Category.LOGIC: 'logic_score',
}
LEVEL_RECOMMENDATIONS = {
    Level.SUPPORT: 'Базовые задания с визуальной поддержкой, короткими инструкциями и частым подкреплением.',
    Level.MEDIUM: 'Смешанная сложность: закрепление базовых навыков и постепенное усложнение.',
    Level.CONFIDENT: 'Самостоятельная работа, задания средней сложности и элементы вызова.',
    Level.ADVANCED: 'Сложные многошаговые задания, творческие задачи и развитие гибкого мышления.',
}


def calculate_category_percentages(session: TestSession):
    answers = session.answers.select_related('question')
    values = OrderedDict()

    for category in CATEGORY_ORDER:
        category_answers = [answer for answer in answers if answer.question.category == category]
        max_score = sum(answer.question.max_score for answer in category_answers)
        actual_score = sum(answer.score for answer in category_answers)
        values[category] = round(actual_score / max_score * 100, 1) if max_score else 0.0

    return values


def predict_level(age: int, percentages):
    """
    Основной путь — K-Means модель, обученная на data/children_data.xlsx.
    Если модель ещё не обучена или зависимости недоступны, используется безопасная
    эвристика, чтобы веб-прототип не падал во время демонстрации.
    """
    try:
        from .ml import predict_level_by_model

        return Level(predict_level_by_model(age, percentages))
    except Exception:
        scores = list(percentages.values())
        overall = sum(scores) / len(scores)
        weakest = min(scores)

        if overall < 45 or weakest < 30:
            return Level.SUPPORT
        if overall < 65:
            return Level.MEDIUM
        if overall < 82:
            return Level.CONFIDENT
        return Level.ADVANCED


def finalize_session(session: TestSession):
    percentages = calculate_category_percentages(session)
    for category, percent in percentages.items():
        setattr(session, CATEGORY_SCORE_FIELDS[category], percent)

    session.overall_score = round(sum(percentages.values()) / len(percentages), 1)
    session.level = predict_level(session.age, percentages)
    session.recommendation = LEVEL_RECOMMENDATIONS[session.level]
    session.save()
    generate_task_plan(session, percentages, n_tasks=20)
    return session


def generate_task_plan(session: TestSession, percentages, n_tasks=20):
    TaskPlanItem.objects.filter(session=session).delete()

    base_count = n_tasks // len(CATEGORY_ORDER)
    extra_count = n_tasks % len(CATEGORY_ORDER)
    weak_categories = sorted(CATEGORY_ORDER, key=lambda category: percentages[category])

    target_counts = {category: base_count for category in CATEGORY_ORDER}
    for category in weak_categories[:extra_count]:
        target_counts[category] += 1

    rng = Random(session.id or 1)
    order = 1

    for category in weak_categories:
        pool = list(DevelopmentTask.objects.filter(
            is_active=True,
            level=session.level,
            category=category,
        ))
        rng.shuffle(pool)
        selected = pool[:target_counts[category]]

        for task in selected:
            TaskPlanItem.objects.create(
                session=session,
                task=task,
                category=category,
                order=order,
            )
            order += 1
