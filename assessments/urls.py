from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('register/', views.register_subject, name='register_subject'),
    path('dashboard/', views.subject_dashboard, name='subject_dashboard'),
    path('test/start/', views.start_test, name='start_test'),
    path('test/<int:session_id>/', views.take_test, name='take_test'),
    path('test/<int:session_id>/result/', views.test_result, name='test_result'),
    path('app/admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('app/subjects/', views.subject_list, name='subject_list'),
    path('app/subjects/<int:user_id>/', views.subject_detail, name='subject_detail'),
]
