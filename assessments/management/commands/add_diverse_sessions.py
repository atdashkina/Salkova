from datetime import timedelta
from random import Random

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from assessments.models import Answer, Category, Question, Role, TestSession, UserProfile
from assessments.services import CATEGORY_ORDER, finalize_session


DEFAULT_PASSWORD = 'child123'

# Базовые профили специально неодинаковые: часть детей имеет ровный профиль,
# часть — выраженные сильные/слабые стороны по отдельным категориям.
BASE_PROFILES = [
    {
        'name': 'низкий стартовый профиль',
        'age': 3,
        'gender': 'М',
        'scores': {Category.FORMS: 20, Category.COLORS: 30, Category.COUNTING: 10, Category.MEMORY: 20, Category.LOGIC: 10},
    },
    {
        'name': 'сильные формы и цвета, слабая логика',
        'age': 4,
        'gender': 'Ж',
        'scores': {Category.FORMS: 80, Category.COLORS: 70, Category.COUNTING: 30, Category.MEMORY: 40, Category.LOGIC: 20},
    },
    {
        'name': 'сильный счёт, слабая память',
        'age': 5,
        'gender': 'М',
        'scores': {Category.FORMS: 40, Category.COLORS: 50, Category.COUNTING: 90, Category.MEMORY: 25, Category.LOGIC: 45},
    },
    {
        'name': 'ровный средний профиль',
        'age': 5,
        'gender': 'Ж',
        'scores': {Category.FORMS: 55, Category.COLORS: 60, Category.COUNTING: 50, Category.MEMORY: 65, Category.LOGIC: 58},
    },
    {
        'name': 'визуальные категории сильнее счёта',
        'age': 6,
        'gender': 'М',
        'scores': {Category.FORMS: 90, Category.COLORS: 85, Category.COUNTING: 35, Category.MEMORY: 60, Category.LOGIC: 55},
    },
    {
        'name': 'сильная память и логика',
        'age': 6,
        'gender': 'Ж',
        'scores': {Category.FORMS: 50, Category.COLORS: 45, Category.COUNTING: 55, Category.MEMORY: 90, Category.LOGIC: 85},
    },
    {
        'name': 'продвинутый ровный профиль',
        'age': 7,
        'gender': 'М',
        'scores': {Category.FORMS: 90, Category.COLORS: 95, Category.COUNTING: 88, Category.MEMORY: 90, Category.LOGIC: 92},
    },
    {
        'name': 'типичный младший ребёнок',
        'age': 3,
        'gender': 'Ж',
        'scores': {Category.FORMS: 45, Category.COLORS: 40, Category.COUNTING: 25, Category.MEMORY: 35, Category.LOGIC: 30},
    },
    {
        'name': 'возраст 7, проседает логика',
        'age': 7,
        'gender': 'Ж',
        'scores': {Category.FORMS: 70, Category.COLORS: 65, Category.COUNTING: 72, Category.MEMORY: 50, Category.LOGIC: 40},
    },
    {
        'name': 'очень сильный счёт',
        'age': 6,
        'gender': 'М',
        'scores': {Category.FORMS: 60, Category.COLORS: 55, Category.COUNTING: 95, Category.MEMORY: 70, Category.LOGIC: 62},
    },
    {
        'name': 'слабая категория цветов',
        'age': 5,
        'gender': 'Ж',
        'scores': {Category.FORMS: 75, Category.COLORS: 25, Category.COUNTING: 65, Category.MEMORY: 70, Category.LOGIC: 68},
    },
    {
        'name': 'слабая категория форм',
        'age': 4,
        'gender': 'М',
        'scores': {Category.FORMS: 30, Category.COLORS: 75, Category.COUNTING: 65, Category.MEMORY: 60, Category.LOGIC: 70},
    },
    {
        'name': 'слабая память',
        'age': 6,
        'gender': 'Ж',
        'scores': {Category.FORMS: 65, Category.COLORS: 65, Category.COUNTING: 70, Category.MEMORY: 20, Category.LOGIC: 60},
    },
    {
        'name': 'слабая логика',
        'age': 7,
        'gender': 'М',
        'scores': {Category.FORMS: 65, Category.COLORS: 80, Category.COUNTING: 75, Category.MEMORY: 70, Category.LOGIC: 25},
    },
    {
        'name': 'контрастный профиль',
        'age': 5,
        'gender': 'Ж',
        'scores': {Category.FORMS: 100, Category.COLORS: 50, Category.COUNTING: 0, Category.MEMORY: 100, Category.LOGIC: 50},
    },
]


class Command(BaseCommand):
    help = 'Добавляет разнообразные завершённые прохождения от разных тестовых пользователей.'

    def add_arguments(self, parser):
        parser.add_argument('--count', type=int, default=15, help='Сколько прохождений добавить. По умолчанию 15.')
        parser.add_argument('--prefix', default='diverse_child', help='Префикс логинов новых пользователей.')
        parser.add_argument('--password', default=DEFAULT_PASSWORD, help='Пароль для созданных пользователей.')
        parser.add_argument('--seed', type=int, default=2026, help='Seed для воспроизводимого распределения баллов по вопросам.')
        parser.add_argument('--replace', action='store_true', help='Удалить пользователей с указанным префиксом перед вставкой.')

    @transaction.atomic
    def handle(self, *args, **options):
        count = options['count']
        prefix = options['prefix'].strip()
        password = options['password']
        seed = options['seed']
        replace = options['replace']

        if count <= 0:
            raise CommandError('Параметр --count должен быть больше 0.')
        if not prefix:
            raise CommandError('Префикс логинов не может быть пустым.')

        questions_by_category = self.get_questions_by_category()
        self.validate_questions(questions_by_category)

        if replace:
            deleted_count, _ = User.objects.filter(username__startswith=f'{prefix}_').delete()
            self.stdout.write(f'Удалены прежние тестовые записи с префиксом {prefix}_: {deleted_count}')

        start_index = self.get_next_user_index(prefix)
        created_sessions = []

        for offset in range(count):
            profile = BASE_PROFILES[offset % len(BASE_PROFILES)]
            profile_round = offset // len(BASE_PROFILES)
            username = f'{prefix}_{start_index + offset:02d}'
            display_name = f'Тестовый ребёнок {start_index + offset:02d}'
            rng = Random(seed + offset)

            user = self.create_subject_user(
                username=username,
                display_name=display_name,
                age=profile['age'],
                gender=profile['gender'],
                password=password,
            )
            session = TestSession.objects.create(
                user=user,
                age=profile['age'],
                gender=profile['gender'],
            )

            for category in CATEGORY_ORDER:
                target_percent = self.with_small_variation(
                    profile['scores'][category],
                    rng=rng,
                    profile_round=profile_round,
                )
                scores = self.distribute_scores(
                    questions=questions_by_category[category],
                    target_percent=target_percent,
                    rng=rng,
                )
                for question, score in scores.items():
                    Answer.objects.create(session=session, question=question, score=score)

            finalize_session(session)

            completed_at = timezone.now() - timedelta(days=count - offset, hours=(offset * 3) % 17)
            created_at = completed_at - timedelta(minutes=18 + offset)
            session.created_at = created_at
            session.completed_at = completed_at
            session.save(update_fields=['created_at', 'completed_at'])

            created_sessions.append(session)
            self.stdout.write(
                f'{username}: {profile["name"]}; '
                f'общий балл {session.overall_score}%; уровень {session.get_level_display()}'
            )

        self.stdout.write(self.style.SUCCESS(f'Добавлено прохождений: {len(created_sessions)}'))
        self.stdout.write(f'Созданные пользователи: {prefix}_{start_index:02d} ... {prefix}_{start_index + count - 1:02d}')
        self.stdout.write(f'Пароль для них: {password}')

    def get_questions_by_category(self):
        questions_by_category = {}
        for category in CATEGORY_ORDER:
            questions_by_category[category] = list(
                Question.objects.filter(is_active=True, category=category).order_by('order')
            )
        return questions_by_category

    def validate_questions(self, questions_by_category):
        missing_categories = [
            Category(category).label
            for category, questions in questions_by_category.items()
            if not questions
        ]
        if missing_categories:
            raise CommandError(
                'В базе нет диагностических вопросов для категорий: '
                + ', '.join(missing_categories)
                + '. Сначала выполните: python manage.py load_excel_data'
            )

    def get_next_user_index(self, prefix):
        existing_usernames = User.objects.filter(username__startswith=f'{prefix}_').values_list('username', flat=True)
        max_index = 0
        for username in existing_usernames:
            suffix = username.replace(f'{prefix}_', '', 1)
            if suffix.isdigit():
                max_index = max(max_index, int(suffix))
        return max_index + 1

    def create_subject_user(self, username, display_name, age, gender, password):
        user, _created = User.objects.get_or_create(username=username)
        user.first_name = display_name
        user.is_staff = False
        user.is_superuser = False
        user.set_password(password)
        user.save()
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'role': Role.SUBJECT,
                'age': age,
                'gender': gender,
            },
        )
        return user

    def with_small_variation(self, base_percent, rng, profile_round):
        # При count > 15 повторяющиеся профили получают небольшое смещение,
        # чтобы данные не были копиями друг друга.
        variation = rng.randint(-6, 6) + profile_round * rng.choice([-3, 3])
        return max(0, min(100, base_percent + variation))

    def distribute_scores(self, questions, target_percent, rng):
        total_max_score = sum(question.max_score for question in questions)
        target_score = round(total_max_score * target_percent / 100)
        target_score = max(0, min(total_max_score, target_score))

        shuffled_questions = list(questions)
        rng.shuffle(shuffled_questions)
        scores = {question: 0 for question in shuffled_questions}
        remaining = target_score

        # Распределяем баллы по одному, чтобы получить неодинаковые ответы
        # даже при одинаковом проценте внутри категории.
        cursor = 0
        safety_limit = total_max_score * 4 + 10
        steps = 0
        while remaining > 0 and steps < safety_limit:
            question = shuffled_questions[cursor % len(shuffled_questions)]
            if scores[question] < question.max_score:
                scores[question] += 1
                remaining -= 1
            cursor += 1
            steps += 1

        return scores
