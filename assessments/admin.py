from django.contrib import admin

from .models import Answer, DevelopmentTask, Question, TaskPlanItem, TestSession, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'role', 'age', 'gender']
    list_filter = ['role', 'age', 'gender']
    search_fields = ['user__username', 'user__first_name', 'user__last_name']


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ['order', 'category', 'text', 'max_score', 'is_active']
    list_filter = ['category', 'is_active']
    search_fields = ['text']
    ordering = ['order']


class AnswerInline(admin.TabularInline):
    model = Answer
    extra = 0
    readonly_fields = ['question', 'score']


class TaskPlanItemInline(admin.TabularInline):
    model = TaskPlanItem
    extra = 0
    readonly_fields = ['task', 'category', 'order']


@admin.register(TestSession)
class TestSessionAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'age', 'completed_at', 'overall_score', 'level']
    list_filter = ['level', 'age', 'completed_at']
    search_fields = ['user__username', 'user__first_name']
    readonly_fields = [
        'forms_score', 'colors_score', 'counting_score', 'memory_score', 'logic_score',
        'overall_score', 'recommendation', 'created_at', 'completed_at'
    ]
    inlines = [AnswerInline, TaskPlanItemInline]


@admin.register(DevelopmentTask)
class DevelopmentTaskAdmin(admin.ModelAdmin):
    list_display = ['level', 'category', 'text', 'is_active']
    list_filter = ['level', 'category', 'is_active']
    search_fields = ['text']


@admin.register(Answer)
class AnswerAdmin(admin.ModelAdmin):
    list_display = ['session', 'question', 'score']
    list_filter = ['question__category']


@admin.register(TaskPlanItem)
class TaskPlanItemAdmin(admin.ModelAdmin):
    list_display = ['session', 'order', 'category', 'task']
    list_filter = ['category', 'task__level']
