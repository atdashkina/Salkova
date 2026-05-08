from collections import Counter

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.db.models import Avg, Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render

from .decorators import admin_required, is_platform_admin, subject_required
from .forms import SubjectRegistrationForm, TestAnswerForm, TestSessionStartForm
from .ml import get_model_status
from .models import Category, Level, Question, TestSession
from .services import CATEGORY_ORDER, finalize_session

CATEGORY_SCORE_META = [
    ('forms_score', 'Формы'),
    ('colors_score', 'Цвета'),
    ('counting_score', 'Счёт'),
    ('memory_score', 'Память'),
    ('logic_score', 'Логика'),
]


def score_zone(value):
    if value < 45:
        return 'zone-weak'
    if value < 70:
        return 'zone-medium'
    return 'zone-strong'


def home(request):
    if not request.user.is_authenticated:
        return render(request, 'assessments/landing.html')
    if is_platform_admin(request.user):
        return redirect('admin_dashboard')
    return redirect('subject_dashboard')


def register_subject(request):
    if request.method == 'POST':
        form = SubjectRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Профиль испытуемого создан.')
            return redirect('subject_dashboard')
    else:
        form = SubjectRegistrationForm()
    return render(request, 'assessments/register.html', {'form': form})


@subject_required
def subject_dashboard(request):
    sessions = request.user.test_sessions.select_related('user').prefetch_related('plan_items')[:10]
    profile = getattr(request.user, 'profile', None)
    return render(request, 'assessments/subject_dashboard.html', {
        'sessions': sessions,
        'profile': profile,
    })


@subject_required
def start_test(request):
    profile = getattr(request.user, 'profile', None)
    initial = {
        'age': getattr(profile, 'age', None),
        'gender': getattr(profile, 'gender', ''),
    }
    if request.method == 'POST':
        form = TestSessionStartForm(request.POST)
        if form.is_valid():
            session = form.save(commit=False)
            session.user = request.user
            session.save()
            return redirect('take_test', session_id=session.id)
    else:
        form = TestSessionStartForm(initial=initial)
    return render(request, 'assessments/start_test.html', {'form': form})


@subject_required
def take_test(request, session_id):
    session = get_object_or_404(TestSession, id=session_id, user=request.user)
    if session.is_completed:
        return redirect('test_result', session_id=session.id)

    questions = Question.objects.filter(is_active=True).order_by('order')

    if request.method == 'POST':
        form = TestAnswerForm(request.POST, questions=questions)
        if form.is_valid():
            form.save_answers(session)
            finalize_session(session)
            session.mark_completed()
            messages.success(request, 'Тест завершён. Персональный план сформирован.')
            return redirect('test_result', session_id=session.id)
    else:
        form = TestAnswerForm(questions=questions)

    question_blocks = []
    for category in CATEGORY_ORDER:
        fields = [form[f'q_{question.id}'] for question in questions.filter(category=category)]
        question_blocks.append({
            'label': Category(category).label,
            'fields': fields,
        })

    return render(request, 'assessments/take_test.html', {
        'session': session,
        'form': form,
        'question_blocks': question_blocks,
    })


@subject_required
def test_result(request, session_id):
    session = get_object_or_404(
        TestSession.objects.prefetch_related('plan_items__task'),
        id=session_id,
        user=request.user,
    )
    plan_by_category = []
    for category in CATEGORY_ORDER:
        items = session.plan_items.filter(category=category).select_related('task')
        plan_by_category.append({
            'label': Category(category).label,
            'items': items,
        })

    profile_scores = [
        {'label': 'Формы', 'value': round(session.forms_score, 1)},
        {'label': 'Цвета', 'value': round(session.colors_score, 1)},
        {'label': 'Счёт', 'value': round(session.counting_score, 1)},
        {'label': 'Память', 'value': round(session.memory_score, 1)},
        {'label': 'Логика', 'value': round(session.logic_score, 1)},
    ]
    result_chart_data = {
        'labels': [item['label'] for item in profile_scores],
        'values': [item['value'] for item in profile_scores],
    }

    return render(request, 'assessments/test_result.html', {
        'session': session,
        'plan_by_category': plan_by_category,
        'profile_scores': profile_scores,
        'result_chart_data': result_chart_data,
    })


def apply_admin_filters(request, queryset):
    filters = {
        'age': request.GET.get('age', '').strip(),
        'gender': request.GET.get('gender', '').strip(),
        'level': request.GET.get('level', '').strip(),
        'date_from': request.GET.get('date_from', '').strip(),
        'date_to': request.GET.get('date_to', '').strip(),
        'subject': request.GET.get('subject', '').strip(),
    }

    if filters['age']:
        queryset = queryset.filter(age=filters['age'])
    if filters['gender']:
        queryset = queryset.filter(gender=filters['gender'])
    if filters['level']:
        queryset = queryset.filter(level=filters['level'])
    if filters['date_from']:
        queryset = queryset.filter(completed_at__date__gte=filters['date_from'])
    if filters['date_to']:
        queryset = queryset.filter(completed_at__date__lte=filters['date_to'])
    if filters['subject']:
        queryset = queryset.filter(
            Q(user__username__icontains=filters['subject']) |
            Q(user__first_name__icontains=filters['subject']) |
            Q(user__last_name__icontains=filters['subject'])
        )

    return queryset, filters


@admin_required
def admin_dashboard(request):
    base_sessions = TestSession.objects.select_related('user').filter(completed_at__isnull=False)
    sessions, filters = apply_admin_filters(request, base_sessions)
    recent_sessions = sessions[:20]

    subjects_count = User.objects.filter(is_staff=False, is_superuser=False).count()
    filtered_subjects_count = sessions.values('user_id').distinct().count()
    sessions_count = sessions.count()
    avg_overall = sessions.aggregate(value=Avg('overall_score'))['value'] or 0
    avg_attempts = round(sessions_count / filtered_subjects_count, 1) if filtered_subjects_count else 0

    model_status = get_model_status()

    aggregates = sessions.aggregate(
        forms_avg=Avg('forms_score'),
        colors_avg=Avg('colors_score'),
        counting_avg=Avg('counting_score'),
        memory_avg=Avg('memory_score'),
        logic_avg=Avg('logic_score'),
    )
    category_averages = [
        {'label': 'Формы', 'value': round(aggregates.get('forms_avg') or 0, 1)},
        {'label': 'Цвета', 'value': round(aggregates.get('colors_avg') or 0, 1)},
        {'label': 'Счёт', 'value': round(aggregates.get('counting_avg') or 0, 1)},
        {'label': 'Память', 'value': round(aggregates.get('memory_avg') or 0, 1)},
        {'label': 'Логика', 'value': round(aggregates.get('logic_avg') or 0, 1)},
    ]
    for item in category_averages:
        item['zone'] = score_zone(item['value'])

    raw_level_counts = Counter(session.get_level_display() for session in sessions if session.level is not None)
    level_distribution = []
    for level, count in raw_level_counts.items():
        percent = round(count / sessions_count * 100, 1) if sessions_count else 0
        level_distribution.append({'label': level, 'count': count, 'percent': percent})
    level_distribution.sort(key=lambda item: item['label'])

    age_summary = []
    for row in sessions.values('age').annotate(value=Avg('overall_score'), count=Count('id')).order_by('age'):
        value = round(row['value'] or 0, 1)
        age_summary.append({
            'age': row['age'],
            'value': value,
            'count': row['count'],
            'zone': score_zone(value),
        })

    gender_summary = []
    for row in sessions.values('gender').annotate(count=Count('id')).order_by('gender'):
        label = row['gender'] or 'Не указан'
        gender_summary.append({'label': label, 'count': row['count']})

    gender_options = list(
        base_sessions.exclude(gender='').values_list('gender', flat=True).distinct().order_by('gender')
    )

    admin_chart_data = {
        'category': {
            'labels': [item['label'] for item in category_averages],
            'values': [item['value'] for item in category_averages],
        },
        'level': {
            'labels': [item['label'] for item in level_distribution],
            'values': [item['count'] for item in level_distribution],
        },
        'age': {
            'labels': [f"{item['age']} лет" for item in age_summary],
            'values': [item['value'] for item in age_summary],
            'counts': [item['count'] for item in age_summary],
        },
        'gender': {
            'labels': [item['label'] for item in gender_summary],
            'values': [item['count'] for item in gender_summary],
        },
    }

    return render(request, 'assessments/admin_dashboard.html', {
        'model_status': model_status,
        'subjects_count': subjects_count,
        'filtered_subjects_count': filtered_subjects_count,
        'sessions_count': sessions_count,
        'avg_overall': round(avg_overall, 1),
        'avg_attempts_per_subject': avg_attempts,
        'level_distribution': level_distribution,
        'category_averages': category_averages,
        'age_summary': age_summary,
        'gender_summary': gender_summary,
        'recent_sessions': recent_sessions,
        'filters': filters,
        'age_options': [
            {'value': str(age), 'label': f'{age} лет', 'selected': filters['age'] == str(age)}
            for age in [3, 4, 5, 6, 7]
        ],
        'gender_options': [
            {'value': gender, 'label': gender, 'selected': filters['gender'] == gender}
            for gender in gender_options
        ],
        'level_options': [
            {'value': str(value), 'label': label, 'selected': filters['level'] == str(value)}
            for value, label in Level.choices
        ],
        'admin_chart_data': admin_chart_data,
    })


@admin_required
def subject_list(request):
    subjects = User.objects.filter(is_staff=False, is_superuser=False).select_related('profile').annotate(
        sessions_total=Count('test_sessions')
    ).order_by('username')
    return render(request, 'assessments/subject_list.html', {'subjects': subjects})


@admin_required
def subject_detail(request, user_id):
    subject = get_object_or_404(User.objects.select_related('profile'), id=user_id)
    sessions = subject.test_sessions.filter(completed_at__isnull=False).order_by('-created_at').prefetch_related('plan_items__task')
    latest_session = sessions.first()

    stats_agg = sessions.aggregate(
        avg_overall=Avg('overall_score'),
        best_overall=Max('overall_score'),
    )
    stats = {
        'total_sessions': sessions.count(),
        'avg_overall': round(stats_agg['avg_overall'] or 0, 1),
        'best_overall': round(stats_agg['best_overall'] or 0, 1),
        'latest_level': latest_session.get_level_display() if latest_session and latest_session.level is not None else '—',
    }

    population_aggregates = TestSession.objects.filter(completed_at__isnull=False).aggregate(
        forms_avg=Avg('forms_score'),
        colors_avg=Avg('colors_score'),
        counting_avg=Avg('counting_score'),
        memory_avg=Avg('memory_score'),
        logic_avg=Avg('logic_score'),
    )

    latest_profile = []
    if latest_session:
        latest_profile = [
            {
                'label': 'Формы',
                'subject_value': round(latest_session.forms_score, 1),
                'population_value': round(population_aggregates.get('forms_avg') or 0, 1),
            },
            {
                'label': 'Цвета',
                'subject_value': round(latest_session.colors_score, 1),
                'population_value': round(population_aggregates.get('colors_avg') or 0, 1),
            },
            {
                'label': 'Счёт',
                'subject_value': round(latest_session.counting_score, 1),
                'population_value': round(population_aggregates.get('counting_avg') or 0, 1),
            },
            {
                'label': 'Память',
                'subject_value': round(latest_session.memory_score, 1),
                'population_value': round(population_aggregates.get('memory_avg') or 0, 1),
            },
            {
                'label': 'Логика',
                'subject_value': round(latest_session.logic_score, 1),
                'population_value': round(population_aggregates.get('logic_avg') or 0, 1),
            },
        ]
        for item in latest_profile:
            item['zone'] = score_zone(item['subject_value'])

    sessions_chronological = list(reversed(list(sessions)))
    session_history = [
        {
            'date': session.completed_at.strftime('%d.%m.%Y %H:%M') if session.completed_at else session.created_at.strftime('%d.%m.%Y %H:%M'),
            'overall_score': round(session.overall_score, 1),
            'level': session.get_level_display() if session.level is not None else '—',
            'zone': score_zone(session.overall_score),
        }
        for session in sessions
    ]

    subject_chart_data = {
        'profile': {
            'labels': [item['label'] for item in latest_profile],
            'subjectValues': [item['subject_value'] for item in latest_profile],
            'populationValues': [item['population_value'] for item in latest_profile],
        },
        'history': {
            'labels': [
                (session.completed_at.strftime('%d.%m %H:%M') if session.completed_at else session.created_at.strftime('%d.%m %H:%M'))
                for session in sessions_chronological
            ],
            'values': [round(session.overall_score, 1) for session in sessions_chronological],
        },
    }

    return render(request, 'assessments/subject_detail.html', {
        'subject': subject,
        'sessions': sessions,
        'stats': stats,
        'latest_profile': latest_profile,
        'session_history': session_history,
        'subject_chart_data': subject_chart_data,
    })
