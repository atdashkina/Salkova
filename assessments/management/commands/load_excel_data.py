from pathlib import Path

import pandas as pd
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from assessments.ml import (
    default_children_path,
    max_score_for_excel_question,
    question_category_from_excel_code,
    train_model,
)
from assessments.models import Answer, DevelopmentTask, Question, Role, TestSession, UserProfile
from assessments.services import finalize_session


DEFAULT_PASSWORD = 'child123'


class Command(BaseCommand):
    help = 'Загружает реальные Excel-файлы: вопросы, банк заданий, детей и обученную K-Means модель.'

    def add_arguments(self, parser):
        base_data = settings.BASE_DIR / 'data'
        parser.add_argument('--children', default=str(base_data / 'children_data.xlsx'))
        parser.add_argument('--questions', default=str(base_data / 'question_meta.xlsx'))
        parser.add_argument('--tasks', default=str(base_data / 'task_bank.xlsx'))
        parser.add_argument('--skip-children', action='store_true', help='Не создавать аккаунты детей и их исторические прохождения.')
        parser.add_argument('--keep-existing-sessions', action='store_true', help='Не удалять ранее импортированные прохождения этих детей.')
        parser.add_argument('--password', default=DEFAULT_PASSWORD, help='Пароль для импортированных аккаунтов детей.')

    @transaction.atomic
    def handle(self, *args, **options):
        children_path = Path(options['children'])
        questions_path = Path(options['questions'])
        tasks_path = Path(options['tasks'])

        self.create_admin_user()
        self.import_questions(questions_path)
        self.import_tasks(tasks_path)

        bundle, _features, _enriched = train_model(children_path=children_path, save=True)
        self.stdout.write(self.style.SUCCESS('ML-модель обучена на children_data.xlsx.'))
        self.stdout.write(f'Silhouette Score: {bundle["metrics"]["silhouette"]}')

        if not options['skip_children']:
            self.import_children(
                children_path=children_path,
                password=options['password'],
                keep_existing_sessions=options['keep_existing_sessions'],
            )

        self.stdout.write(self.style.SUCCESS('Excel-данные загружены.'))
        self.stdout.write('Администратор: admin / admin123')
        self.stdout.write(f'Импортированные дети: логины из столбца ID в нижнем регистре, пароль: {options["password"]}')

    def create_admin_user(self):
        admin, _ = User.objects.get_or_create(username='admin')
        admin.is_staff = True
        admin.is_superuser = True
        admin.set_password('admin123')
        admin.save()
        UserProfile.objects.update_or_create(user=admin, defaults={'role': Role.ADMIN})

    def import_questions(self, questions_path: Path):
        if not questions_path.exists():
            raise FileNotFoundError(f'Не найден файл с вопросами: {questions_path}')

        meta_df = pd.read_excel(questions_path)
        required = {'Задание', 'Описание задания'}
        if not required.issubset(meta_df.columns):
            raise ValueError(f'В question_meta.xlsx должны быть столбцы: {sorted(required)}')

        imported = 0
        for order, (_, row) in enumerate(meta_df.iterrows(), start=1):
            code = str(row['Задание']).strip()
            text = str(row['Описание задания']).strip()
            Question.objects.update_or_create(
                order=order,
                defaults={
                    'category': question_category_from_excel_code(code),
                    'text': text,
                    'max_score': max_score_for_excel_question(code),
                    'is_active': True,
                },
            )
            imported += 1

        self.stdout.write(f'Диагностические задания: {imported}')

    def import_tasks(self, tasks_path: Path):
        if not tasks_path.exists():
            raise FileNotFoundError(f'Не найден файл с банком заданий: {tasks_path}')

        task_df = pd.read_excel(tasks_path)
        required = {'Уровень', 'Категория', 'Задание'}
        if not required.issubset(task_df.columns):
            raise ValueError(f'В task_bank.xlsx должны быть столбцы: {sorted(required)}')

        imported = 0
        for _, row in task_df.iterrows():
            text = str(row['Задание']).strip()
            if not text:
                continue
            DevelopmentTask.objects.update_or_create(
                level=int(row['Уровень']),
                category=str(row['Категория']).strip(),
                text=text,
                defaults={'is_active': True},
            )
            imported += 1

        self.stdout.write(f'Развивающие задания: {imported}')

    def import_children(self, children_path: Path, password: str, keep_existing_sessions: bool):
        if not children_path.exists():
            raise FileNotFoundError(f'Не найден файл с детьми: {children_path}')

        children_df = pd.read_excel(children_path)
        required = {'ID', 'Возраст', 'Пол'}
        if not required.issubset(children_df.columns):
            raise ValueError(f'В children_data.xlsx должны быть столбцы: {sorted(required)}')

        question_columns = [col for col in children_df.columns if col not in ['ID', 'Возраст', 'Пол']]
        questions = list(Question.objects.filter(is_active=True).order_by('order'))
        if len(questions) < len(question_columns):
            raise ValueError('В базе меньше диагностических вопросов, чем столбцов ответов в children_data.xlsx.')
        question_by_code = {code: questions[index] for index, code in enumerate(question_columns)}

        imported = 0
        for _, row in children_df.iterrows():
            username = str(row['ID']).strip().lower()
            user, _ = User.objects.get_or_create(username=username, defaults={'first_name': str(row['ID']).strip()})
            user.first_name = str(row['ID']).strip()
            user.set_password(password)
            user.save()
            UserProfile.objects.update_or_create(
                user=user,
                defaults={
                    'role': Role.SUBJECT,
                    'age': int(row['Возраст']),
                    'gender': str(row['Пол']).strip(),
                },
            )

            if not keep_existing_sessions:
                TestSession.objects.filter(user=user).delete()

            session = TestSession.objects.create(
                user=user,
                age=int(row['Возраст']),
                gender=str(row['Пол']).strip(),
            )
            for code in question_columns:
                Answer.objects.create(
                    session=session,
                    question=question_by_code[code],
                    score=int(row[code]),
                )
            finalize_session(session)
            session.mark_completed()
            imported += 1

        self.stdout.write(f'Импортированные испытуемые и прохождения: {imported}')
