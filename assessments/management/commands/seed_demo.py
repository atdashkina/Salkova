from random import Random

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from assessments.models import Answer, Category, DevelopmentTask, Level, Question, Role, TestSession, UserProfile
from assessments.services import finalize_session


QUESTION_TEXTS = {
    Category.FORMS: [
        'Покажи круг среди фигур',
        'Покажи треугольник среди фигур',
        'Покажи квадрат среди фигур',
        'Найди предмет круглой формы',
        'Найди предмет квадратной формы',
        'Назови фигуру на картинке',
        'Сравни две фигуры и найди одинаковые',
        'Собери фигуру из двух частей',
        'Нарисуй круг по образцу',
        'Нарисуй простую фигуру по инструкции',
    ],
    Category.COLORS: [
        'Покажи красный предмет',
        'Покажи синий предмет',
        'Покажи зелёный предмет',
        'Назови цвет солнца на картинке',
        'Назови цвет травы на картинке',
        'Разложи предметы по двум цветам',
        'Найди лишний предмет по цвету',
        'Подбери пару одинакового цвета',
        'Скажи, какого цвета небо',
        'Выбери нужный карандаш по инструкции',
    ],
    Category.COUNTING: [
        'Посчитай 3 кубика',
        'Посчитай 5 звёздочек',
        'Сравни, где предметов больше',
        'Сравни, где предметов меньше',
        'Покажи цифру 1',
        'Покажи цифру 2',
        'Покажи цифру 3',
        'Дай столько же фишек, сколько на карточке',
        'Продолжи счёт от 1 до 5',
        'Реши простую задачу на один предмет больше',
    ],
    Category.MEMORY: [
        'Запомни 2 предмета и назови их',
        'Запомни 3 предмета и назови их',
        'Повтори два хлопка',
        'Повтори последовательность хлопок-топот',
        'Найди исчезнувший предмет',
        'Запомни расположение двух карточек',
        'Повтори короткую фразу',
        'Вспомни цвет показанной фигуры',
        'Повтори три движения по образцу',
        'Расскажи, что было на картинке',
    ],
    Category.LOGIC: [
        'Найди лишний предмет в группе',
        'Продолжи простой ряд',
        'Соедини предмет и его тень',
        'Найди пару по смыслу',
        'Разложи предметы по группам',
        'Выбери предмет для заданной ситуации',
        'Определи, что сначала, а что потом',
        'Найди ошибку на картинке',
        'Дополни недостающую часть изображения',
        'Объясни, почему предмет лишний',
    ],
}

TASK_PATTERNS = {
    Level.SUPPORT: [
        'Выполни с подсказкой взрослого: {topic}.',
        'Выбери правильный вариант из двух: {topic}.',
        'Повтори действие по образцу: {topic}.',
        'Покажи ответ рукой или фишкой: {topic}.',
        'Сделай короткое упражнение на закрепление: {topic}.',
        'Найди один правильный предмет: {topic}.',
        'Выполни задание вместе со взрослым: {topic}.',
        'Сравни два варианта и выбери нужный: {topic}.',
    ],
    Level.MEDIUM: [
        'Реши задание с небольшой подсказкой: {topic}.',
        'Объясни свой выбор одним предложением: {topic}.',
        'Найди правильный ответ среди трёх вариантов: {topic}.',
        'Сделай упражнение и проверь себя по образцу: {topic}.',
        'Выполни два последовательных шага: {topic}.',
        'Закрепи навык в игровой форме: {topic}.',
        'Сравни несколько предметов: {topic}.',
        'Повтори задание без помощи после примера: {topic}.',
    ],
    Level.CONFIDENT: [
        'Выполни задание самостоятельно: {topic}.',
        'Реши задачу с двумя условиями: {topic}.',
        'Найди закономерность и объясни её: {topic}.',
        'Придумай похожий пример: {topic}.',
        'Проверь правильность ответа самостоятельно: {topic}.',
        'Выполни упражнение на скорость и точность: {topic}.',
        'Сравни, классифицируй и назови правило: {topic}.',
        'Сделай задание в новой ситуации: {topic}.',
    ],
    Level.ADVANCED: [
        'Реши сложное многошаговое задание: {topic}.',
        'Придумай собственное задание для другого ребёнка: {topic}.',
        'Объясни ход решения подробно: {topic}.',
        'Найди несколько возможных решений: {topic}.',
        'Составь небольшой рассказ или правило: {topic}.',
        'Выполни творческую вариацию упражнения: {topic}.',
        'Сравни разные стратегии решения: {topic}.',
        'Сделай задание с дополнительным ограничением: {topic}.',
    ],
}

CATEGORY_TOPICS = {
    Category.FORMS: 'формы, размер и расположение предметов',
    Category.COLORS: 'цвета, оттенки и группировка предметов по цвету',
    Category.COUNTING: 'счёт, количество и сравнение групп предметов',
    Category.MEMORY: 'запоминание предметов, движений и коротких последовательностей',
    Category.LOGIC: 'логические связи, лишний предмет и продолжение ряда',
}


class Command(BaseCommand):
    help = 'Создаёт демо-вопросы, банк развивающих заданий и тестовые аккаунты.'

    def handle(self, *args, **options):
        self.create_users()
        self.create_questions()
        self.create_tasks()
        self.create_demo_session()
        self.stdout.write(self.style.SUCCESS('Демо-данные созданы.'))
        self.stdout.write('Администратор: admin / admin123')
        self.stdout.write('Испытуемый: child / child123')

    def create_users(self):
        admin, _ = User.objects.get_or_create(username='admin', defaults={'is_staff': True, 'is_superuser': True})
        admin.is_staff = True
        admin.is_superuser = True
        admin.set_password('admin123')
        admin.save()
        UserProfile.objects.update_or_create(user=admin, defaults={'role': Role.ADMIN})

        child, _ = User.objects.get_or_create(username='child', defaults={'first_name': 'Демо ребёнок'})
        child.set_password('child123')
        child.save()
        UserProfile.objects.update_or_create(user=child, defaults={'role': Role.SUBJECT, 'age': 5, 'gender': 'М'})

    def create_questions(self):
        order = 1
        for category in [Category.FORMS, Category.COLORS, Category.COUNTING, Category.MEMORY, Category.LOGIC]:
            for text in QUESTION_TEXTS[category]:
                Question.objects.update_or_create(
                    order=order,
                    defaults={
                        'category': category,
                        'text': text,
                        'max_score': 3 if category == Category.COUNTING else 1,
                        'is_active': True,
                    },
                )
                order += 1

    def create_tasks(self):
        for level in [Level.SUPPORT, Level.MEDIUM, Level.CONFIDENT, Level.ADVANCED]:
            for category in [Category.FORMS, Category.COLORS, Category.COUNTING, Category.MEMORY, Category.LOGIC]:
                for pattern in TASK_PATTERNS[level]:
                    text = pattern.format(topic=CATEGORY_TOPICS[category])
                    DevelopmentTask.objects.get_or_create(level=level, category=category, text=text)

    def create_demo_session(self):
        child = User.objects.get(username='child')
        if child.test_sessions.filter(completed_at__isnull=False).exists():
            return

        session = TestSession.objects.create(user=child, age=5, gender='М')
        rng = Random(7)
        for question in Question.objects.filter(is_active=True):
            if question.category == Category.COUNTING:
                score = rng.choice([1, 2, 2, 3])
            else:
                score = rng.choice([0, 1, 1, 1])
            Answer.objects.create(session=session, question=question, score=score)
        finalize_session(session)
        session.mark_completed()
