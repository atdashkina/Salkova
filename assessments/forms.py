from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Answer, Category, Question, Role, TestSession, UserProfile


GENDER_CHOICES = [
    ('', 'Не указано'),
    ('М', 'Мальчик'),
    ('Ж', 'Девочка'),
]


class SubjectRegistrationForm(UserCreationForm):
    first_name = forms.CharField(label='Имя', max_length=100, required=False)
    age = forms.IntegerField(label='Возраст', min_value=3, max_value=7)
    gender = forms.ChoiceField(label='Пол', choices=GENDER_CHOICES, required=False)

    class Meta:
        model = User
        fields = ['username', 'first_name', 'age', 'gender', 'password1', 'password2']
        labels = {'username': 'Логин'}

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data.get('first_name', '')
        if commit:
            user.save()
            UserProfile.objects.create(
                user=user,
                role=Role.SUBJECT,
                age=self.cleaned_data['age'],
                gender=self.cleaned_data.get('gender', ''),
            )
        return user


class TestSessionStartForm(forms.ModelForm):
    gender = forms.ChoiceField(label='Пол', choices=GENDER_CHOICES, required=False)

    class Meta:
        model = TestSession
        fields = ['age', 'gender']
        labels = {'age': 'Возраст', 'gender': 'Пол'}


class TestAnswerForm(forms.Form):
    def __init__(self, *args, questions=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.questions = list(questions or Question.objects.filter(is_active=True))
        for question in self.questions:
            choices = [(score, str(score)) for score in range(question.max_score + 1)]
            help_text = '0 — неверно, 1 — верно' if question.max_score == 1 else '0–3 балла'
            self.fields[f'q_{question.id}'] = forms.ChoiceField(
                label=f'{question.order}. {question.text}',
                choices=choices,
                help_text=help_text,
                widget=forms.RadioSelect,
            )

    def save_answers(self, session):
        for question in self.questions:
            score = int(self.cleaned_data[f'q_{question.id}'])
            Answer.objects.update_or_create(
                session=session,
                question=question,
                defaults={'score': score},
            )
