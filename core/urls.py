from django.urls import path
from . import ict_views, views, notification_views
from .pwa import service_worker

app_name = 'core'

from .health import readiness

urlpatterns = [
    path('health/ready/', readiness, name='readiness'),
    path('robots.txt', views.robots_txt, name='robots_txt'),
    path('sitemap.xml', views.sitemap_xml, name='sitemap'),
    path('service-worker.js', service_worker, name='service_worker'),
    path('', views.home, name='home'),
    path('about/', views.about, name='about'),
    path('patrons/', views.patrons, name='patrons'),
    path('leadership/', views.leadership, name='leadership'),
    path('profile/<int:user_id>/', views.view_profile, name='view_profile'),
    path('impact/', views.impact, name='impact'),
    path('opportunities/', views.opportunities, name='opportunities'),
    path('opportunities/archive/', views.opportunities_archive, name='opportunities_archive'),
    path('opportunities/<slug:slug>/report/', views.report_opportunity, name='report_opportunity'),
    path('opportunities/<slug:slug>/', views.opportunity_detail, name='opportunity_detail'),
    path('community/', views.community, name='community'),
    path('community/initiative/<int:pk>/', views.community_initiative_detail, name='community_initiative_detail'),
    path('community/report/', views.community_report, name='community_report'),
    path('community/report/submitted/', views.community_report_submitted, name='community_report_submitted'),
    path('advocacy/', views.advocacy, name='advocacy'),
    path('advocacy/<int:pk>/', views.advocacy_detail, name='advocacy_detail'),
    path('civic/', views.civic, name='civic'),
    path('civic/education/', views.civic_education, name='civic_education'),
    path('civic/governance/', views.civic_governance, name='civic_governance'),
    path('civic/community-voice/', views.community_voice, name='community_voice'),
    path('civic/election-observation/', views.election_observation, name='election_observation'),
    path('report-a-story/', views.report_a_story, name='report_a_story'),
    path('gallery/', views.gallery, name='gallery'),
    path('contact/', views.contact, name='contact'),
    path('support-us/', views.support_us, name='support_us'),
    path('faq/', views.faq, name='faq'),
    path('download-app/', views.download_app, name='download_app'),
    path('download-app/apk/', views.download_app_apk, name='download_app_apk'),
    path('code-of-conduct/', views.code_of_conduct, name='code_of_conduct'),
    path('methodology/', views.methodology, name='methodology'),
    path('corrections/', views.corrections, name='corrections'),
    path('privacy/', views.privacy_policy, name='privacy_policy'),
    path('submit-report/', views.submit_report, name='submit_report'),
    path('review-report/<int:report_id>/', views.review_report, name='review_report'),
    path('network-rankings/', views.network_rankings, name='network_rankings'),
    path('ict-admin/', ict_views.ict_admin_console, name='ict_admin'),
    path('ict-admin/voice-tasks/', ict_views.ict_task_performance, name='ict_task_performance'),
    path('notifications/', notification_views.notification_list, name='notification_list'),
    path('notifications/<int:pk>/', notification_views.notification_detail, name='notification_detail'),
    path('notifications/mark-read/', views.mark_notifications_read, name='mark_notifications_read'),
]
