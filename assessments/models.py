from django.conf import settings
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Role(models.TextChoices):
    SUBJECT = 'subject', 'Испытуемый'
    ADMIN = 'admin', 'Администратор'


class Category(models.TextChoices):
    FORMS = 'forms', 'Формы'
    COLORS = 'colors', 'Цвета'
    COUNTING = 'counting', 'Счёт'
    MEMORY = 'memory', 'Память'
    LOGIC = 'logic', 'Логика'


class Level(models.IntegerChoices):
    SUPPORT = 0, 'А — требует поддержки'
    MEDIUM = 1, 'Б — средний'
    CONFIDENT = 2, 'В — уверенный'
    ADVANCED = 3, 'Г — продвинутый'


class UserProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.SUBJECT)
    age = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(3), MaxValueValidator(7)])
    gender = models.CharField(max_length=20, blank=True)

    class Meta:
        verbose_name = 'Профиль пользователя'
        verbose_name_plural = 'Профили пользователей'

    def __str__(self):
        return f'{self.user.username} — {self.get_role_display()}'


class Question(models.Model):
    category = models.CharField(max_length=20, choices=Category.choices)
    text = models.CharField(max_length=255)
    max_score = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(3)])
    order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'Диагностическое задание'
        verbose_name_plural = 'Диагностические задания'

    def __str__(self):
        return f'{self.order}. {self.get_category_display()}: {self.text}'


class TestSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='test_sessions')
    age = models.PositiveSmallIntegerField(validators=[MinValueValidator(3), MaxValueValidator(7)])
    gender = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    forms_score = models.FloatField(default=0)
    colors_score = models.FloatField(default=0)
    counting_score = models.FloatField(default=0)
    memory_score = models.FloatField(default=0)
    logic_score = models.FloatField(default=0)
    overall_score = models.FloatField(default=0)

    level = models.PositiveSmallIntegerField(choices=Level.choices, null=True, blank=True)
    recommendation = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Прохождение теста'
        verbose_name_plural = 'Прохождения тестов'

    @property
    def is_completed(self):
        return self.completed_at is not None

    def mark_completed(self):
        self.completed_at = timezone.now()
        self.save(update_fields=['completed_at'])

    def __str__(self):
        return f'Тест {self.user.username} от {self.created_at:%d.%m.%Y %H:%M}'


class Answer(models.Model):
    session = models.ForeignKey(TestSession, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    score = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(3)])

    class Meta:
        unique_together = ['session', 'question']
        verbose_name = 'Ответ'
        verbose_name_plural = 'Ответы'

    def __str__(self):
        return f'{self.session_id}: {self.question_id} = {self.score}'


class DevelopmentTask(models.Model):
    level = models.PositiveSmallIntegerField(choices=Level.choices)
    category = models.CharField(max_length=20, choices=Category.choices)
    text = models.CharField(max_length=500)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['level', 'category', 'id']
        verbose_name = 'Развивающее задание'
        verbose_name_plural = 'Развивающие задания'

    def __str__(self):
        return f'{self.get_level_display()} / {self.get_category_display()}: {self.text[:60]}'


class TaskPlanItem(models.Model):
    session = models.ForeignKey(TestSession, on_delete=models.CASCADE, related_name='plan_items')
    task = models.ForeignKey(DevelopmentTask, on_delete=models.CASCADE)
    category = models.CharField(max_length=20, choices=Category.choices)
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ['order']
        verbose_name = 'Пункт плана'
        verbose_name_plural = 'Пункты планов'

    def __str__(self):
        return f'{self.session_id}: {self.order}. {self.task.text[:50]}'
