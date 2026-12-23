from django.urls import path
from . import ict_views, views, notification_views
from .pwa import service_worker

app_name = 'core'

from .health import readiness
from .public_cache import public_cache

# §63: anonymous public read pages are cached for 120s (sitemap and
# robots 300s) so repeat readers/crawlers do not re-read Neon on
# every hit. Signed-in requests bypass the cache entirely; forms,
# profiles and member pages are never wrapped.
_pub = public_cache(120)
_pub_long = public_cache(300)

urlpatterns = [
    path('health/ready/', readiness, name='readiness'),
    path('robots.txt', _pub_long(views.robots_txt), name='robots_txt'),
    path('sitemap.xml', _pub_long(views.sitemap_xml), name='sitemap'),
    path('service-worker.js', service_worker, name='service_worker'),
    path('', _pub(views.home), name='home'),
    path('about/', _pub(views.about), name='about'),
    path('patrons/', _pub(views.patrons), name='patrons'),
    path('leadership/', _pub(views.leadership), name='leadership'),
    # §67: anonymous-cached; signed-in bypass keeps the phone-icon rule exact.
    path('profile/<int:user_id>/', _pub(views.view_profile), name='view_profile'),
    path('impact/', _pub(views.impact), name='impact'),
    path('opportunities/', _pub(views.opportunities), name='opportunities'),
    path('opportunities/archive/', _pub(views.opportunities_archive), name='opportunities_archive'),
    path('opportunities/<slug:slug>/report/', views.report_opportunity, name='report_opportunity'),
    path('opportunities/<slug:slug>/', _pub(views.opportunity_detail), name='opportunity_detail'),
    path('community/', _pub(views.community), name='community'),
    path('community/initiative/<int:pk>/', _pub(views.community_initiative_detail), name='community_initiative_detail'),
    path('community/report/', views.community_report, name='community_report'),
    path('community/report/submitted/', views.community_report_submitted, name='community_report_submitted'),
    path('advocacy/', _pub(views.advocacy), name='advocacy'),
    path('advocacy/<int:pk>/', _pub(views.advocacy_detail), name='advocacy_detail'),
    path('civic/', _pub(views.civic), name='civic'),
    path('civic/education/', _pub(views.civic_education), name='civic_education'),
    path('civic/governance/', _pub(views.civic_governance), name='civic_governance'),
    path('civic/community-voice/', _pub(views.community_voice), name='community_voice'),
    path('civic/election-observation/', _pub(views.election_observation), name='election_observation'),
    path('report-a-story/', views.report_a_story, name='report_a_story'),
    path('gallery/', _pub(views.gallery), name='gallery'),
    path('contact/', views.contact, name='contact'),
    path('support-us/', _pub(views.support_us), name='support_us'),
    path('faq/', _pub(views.faq), name='faq'),
    path('download-app/', _pub(views.download_app), name='download_app'),
    path('download-app/apk/', views.download_app_apk, name='download_app_apk'),
    path('code-of-conduct/', _pub(views.code_of_conduct), name='code_of_conduct'),
    path('methodology/', _pub(views.methodology), name='methodology'),
    path('corrections/', _pub(views.corrections), name='corrections'),
    path('privacy/', _pub(views.privacy_policy), name='privacy_policy'),
    path('submit-report/', views.submit_report, name='submit_report'),
    path('review-report/<int:report_id>/', views.review_report, name='review_report'),
    # §67: anonymous-cached; signed-in leaders bypass and still see internal data.
    path('network-rankings/', _pub(views.network_rankings), name='network_rankings'),
    path('ict-admin/', ict_views.ict_admin_console, name='ict_admin'),
    path('ict-admin/voice-tasks/', ict_views.ict_task_performance, name='ict_task_performance'),
    path('notifications/', notification_views.notification_list, name='notification_list'),
    path('notifications/<int:pk>/', notification_views.notification_detail, name='notification_detail'),
    path('notifications/mark-read/', views.mark_notifications_read, name='mark_notifications_read'),
]
