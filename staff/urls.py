from django.urls import path
from . import views, voice_task_views

app_name = 'staff'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register, name='register'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboards/general-member/', views.general_member_dashboard, name='general_member_dashboard'),
    path('profile/', views.profile, name='profile'),
    path('generate-id-tag/', views.generate_id_tag, name='generate_id_tag'),
    path('change-password/', views.change_password, name='change_password'),
    path('forgot-password/', views.forgot_password, name='forgot_password'),
    path('reset-password/<uidb64>/<token>/', views.reset_password, name='reset_password'),
    
    path('api/check-vacant-roles/', views.check_vacant_roles, name='check_vacant_roles'),
    path('api/get-lgas/', views.get_lgas_by_zone, name='get_lgas'),
    path('api/get-wards/', views.get_wards_by_lga, name='get_wards'),
    
    path('dashboards/president/', views.president_dashboard, name='president_dashboard'),
    path('export-members-csv/', views.export_members_csv, name='export_members_csv'),
    path('export-members-pdf/', views.export_members_pdf, name='export_members_pdf'),
    path('approve-members/', views.approve_members, name='approve_members'),
    path('review-applicant/<int:user_id>/', views.review_applicant, name='review_applicant'),
    path('manage-staff/', views.manage_staff, name='manage_staff'),
    path('my-jurisdiction-members/', views.my_jurisdiction_members, name='my_jurisdiction_members'),
    path('view-reports/', views.view_reports, name='view_reports'),
    path('disciplinary-actions/', views.disciplinary_actions, name='disciplinary_actions'),
    path('disciplinary-actions/create/', views.create_disciplinary_action, name='create_disciplinary_action'),
    path('disciplinary-actions/<int:action_id>/approve/', views.approve_disciplinary_action, name='approve_disciplinary_action'),
    path('disciplinary-actions/<int:action_id>/reject/', views.reject_disciplinary_action, name='reject_disciplinary_action'),
    
    path('dashboards/media-director/', views.media_director_dashboard, name='media_director_dashboard'),
    path('dashboards/treasurer/', views.treasurer_dashboard, name='treasurer_dashboard'),
    path('dashboards/financial-secretary/', views.financial_secretary_dashboard, name='financial_secretary_dashboard'),
    path('dashboards/organizing-secretary/', views.organizing_secretary_dashboard, name='organizing_secretary_dashboard'),
    path('dashboards/general-secretary/', views.general_secretary_dashboard, name='general_secretary_dashboard'),
    path('dashboards/zonal-coordinator/', views.zonal_coordinator_dashboard, name='zonal_coordinator_dashboard'),
    path('dashboards/lga-coordinator/', views.lga_coordinator_dashboard, name='lga_coordinator_dashboard'),
    path('dashboards/ward-coordinator/', views.ward_coordinator_dashboard, name='ward_coordinator_dashboard'),
    
    path('dashboards/vice-president/', views.vice_president_dashboard, name='vice_president_dashboard'),
    path('dashboards/assistant-general-secretary/', views.assistant_general_secretary_dashboard, name='assistant_general_secretary_dashboard'),
    path('dashboards/state-supervisor/', views.state_supervisor_dashboard, name='state_supervisor_dashboard'),
    path('dashboards/legal-ethics-adviser/', views.legal_ethics_adviser_dashboard, name='legal_ethics_adviser_dashboard'),
    path('dashboards/director-of-mobilization/', views.director_of_mobilization_dashboard, name='director_of_mobilization_dashboard'),
    path('dashboards/assistant-director-of-mobilization/', views.assistant_director_of_mobilization_dashboard, name='assistant_director_of_mobilization_dashboard'),
    path('dashboards/assistant-organizing-secretary/', views.assistant_organizing_secretary_dashboard, name='assistant_organizing_secretary_dashboard'),
    path('dashboards/auditor-general/', views.auditor_general_dashboard, name='auditor_general_dashboard'),
    path('dashboards/welfare-officer/', views.welfare_officer_dashboard, name='welfare_officer_dashboard'),
    path('dashboards/youth-empowerment-officer/', views.youth_empowerment_officer_dashboard, name='youth_empowerment_officer_dashboard'),
    path('dashboards/women-leader/', views.women_leader_dashboard, name='women_leader_dashboard'),
    path('dashboards/assistant-women-leader/', views.assistant_women_leader_dashboard, name='assistant_women_leader_dashboard'),
    path('dashboards/assistant-media-director/', views.assistant_media_director_dashboard, name='assistant_media_director_dashboard'),
    path('dashboards/pr-officer/', views.pr_officer_dashboard, name='pr_officer_dashboard'),
    
    path('dashboards/zonal-secretary/', views.zonal_secretary_dashboard, name='zonal_secretary_dashboard'),
    path('dashboards/zonal-publicity-officer/', views.zonal_publicity_officer_dashboard, name='zonal_publicity_officer_dashboard'),
    
    path('dashboards/lga-secretary/', views.lga_secretary_dashboard, name='lga_secretary_dashboard'),
    path('dashboards/lga-organizing-secretary/', views.lga_organizing_secretary_dashboard, name='lga_organizing_secretary_dashboard'),
    path('dashboards/lga-treasurer/', views.lga_treasurer_dashboard, name='lga_treasurer_dashboard'),
    path('dashboards/lga-publicity-officer/', views.lga_publicity_officer_dashboard, name='lga_publicity_officer_dashboard'),
    path('dashboards/lga-supervisor/', views.lga_supervisor_dashboard, name='lga_supervisor_dashboard'),
    path('dashboards/lga-women-leader/', views.lga_women_leader_dashboard, name='lga_women_leader_dashboard'),
    path('dashboards/lga-welfare-officer/', views.lga_welfare_officer_dashboard, name='lga_welfare_officer_dashboard'),
    path('dashboards/lga-contact-mobilization/', views.lga_contact_mobilization_dashboard, name='lga_contact_mobilization_dashboard'),
    path('dashboards/lga-adviser/', views.lga_adviser_dashboard, name='lga_adviser_dashboard'),
    
    path('dashboards/ward-secretary/', views.ward_secretary_dashboard, name='ward_secretary_dashboard'),
    path('dashboards/ward-organizing-secretary/', views.ward_organizing_secretary_dashboard, name='ward_organizing_secretary_dashboard'),
    path('dashboards/ward-treasurer/', views.ward_treasurer_dashboard, name='ward_treasurer_dashboard'),
    path('dashboards/ward-publicity-officer/', views.ward_publicity_officer_dashboard, name='ward_publicity_officer_dashboard'),
    path('dashboards/ward-financial-secretary/', views.ward_financial_secretary_dashboard, name='ward_financial_secretary_dashboard'),
    path('dashboards/ward-supervisor/', views.ward_supervisor_dashboard, name='ward_supervisor_dashboard'),
    path('dashboards/ward-adviser/', views.ward_adviser_dashboard, name='ward_adviser_dashboard'),
    
    path('edit-member/<int:user_id>/', views.edit_member_role, name='edit_member_role'),
    path('promote-member/<int:user_id>/', views.promote_member, name='promote_member'),
    path('demote-member/<int:user_id>/', views.demote_member, name='demote_member'),
    path('dismiss-member/<int:user_id>/', views.dismiss_member, name='dismiss_member'),
    path('suspend-member/<int:user_id>/', views.suspend_member, name='suspend_member'),
    path('reinstate-member/<int:user_id>/', views.reinstate_member, name='reinstate_member'),
    path('swap-positions/', views.swap_positions, name='swap_positions'),
    
    path('member-mobilization/', views.member_mobilization, name='member_mobilization'),
    path('women-members/', views.women_members, name='women_members'),
    
    # Women's Program Management URLs
    path('womens-programs/', views.womens_programs_list, name='womens_programs_list'),
    path('womens-programs/create/', views.create_womens_program, name='create_womens_program'),
    path('womens-programs/<int:program_id>/edit/', views.edit_womens_program, name='edit_womens_program'),
    path('womens-programs/<int:program_id>/delete/', views.delete_womens_program, name='delete_womens_program'),
    path('womens-programs/<int:program_id>/participants/', views.manage_program_participants, name='manage_program_participants'),
    
    # FAQ Management URLs
    path('faq/', views.faq_list, name='faq_list'),
    path('faq/create/', views.create_faq, name='create_faq'),
    path('faq/<int:faq_id>/edit/', views.edit_faq, name='edit_faq'),
    path('faq/<int:faq_id>/delete/', views.delete_faq, name='delete_faq'),
    path('faq/<int:faq_id>/toggle/', views.toggle_faq_status, name='toggle_faq_status'),
    
    # Legal Review URLs
    path('legal-review/', views.legal_review_queue, name='legal_review_queue'),
    path('legal-review/<int:action_id>/', views.legal_review_action, name='legal_review_action'),
    
    # Youth Program Management URLs
    path('youth-programs/', views.youth_programs_list, name='youth_programs_list'),
    path('youth-programs/create/', views.create_youth_program, name='create_youth_program'),
    path('youth-programs/<int:program_id>/edit/', views.edit_youth_program, name='edit_youth_program'),
    path('youth-programs/<int:program_id>/delete/', views.delete_youth_program, name='delete_youth_program'),
    path('youth-programs/<int:program_id>/participants/', views.manage_youth_participants, name='manage_youth_participants'),
    
    # Welfare Program Management URLs
    path('welfare-programs/', views.welfare_programs_list, name='welfare_programs_list'),
    path('welfare-programs/create/', views.create_welfare_program, name='create_welfare_program'),
    path('welfare-programs/<int:program_id>/edit/', views.edit_welfare_program, name='edit_welfare_program'),
    path('welfare-programs/<int:program_id>/delete/', views.delete_welfare_program, name='delete_welfare_program'),
    path('welfare-programs/<int:program_id>/beneficiaries/', views.manage_welfare_beneficiaries, name='manage_welfare_beneficiaries'),
    
    # Audit Report URLs
    path('audit-reports/create/', views.create_audit_report, name='create_audit_report'),
    path('audit-reports/<int:report_id>/edit/', views.edit_audit_report, name='edit_audit_report'),
    path('audit-reports/<int:report_id>/submit/', views.submit_audit_report, name='submit_audit_report'),
    
    # Vice President URLs
    path('vice-president/staff-directory/', views.vice_president_staff_directory, name='vice_president_staff_directory'),
    path('vice-president/disciplinary-review/', views.vice_president_disciplinary_review, name='vice_president_disciplinary_review'),
    
    # Community Outreach URLs (PR Officer)
    path('outreach/', views.outreach_list, name='outreach_list'),
    path('outreach/create/', views.create_outreach, name='create_outreach'),
    path('outreach/<int:pk>/edit/', views.edit_outreach, name='edit_outreach'),
    path('outreach/<int:pk>/delete/', views.delete_outreach, name='delete_outreach'),
    
    # Ward Meeting URLs
    path('ward-meetings/', views.ward_meetings_list, name='ward_meetings_list'),
    path('ward-meetings/create/', views.create_ward_meeting, name='create_ward_meeting'),
    path('ward-meetings/<int:pk>/edit/', views.edit_ward_meeting, name='edit_ward_meeting'),
    path('ward-meetings/<int:pk>/attendance/', views.manage_ward_meeting_attendance, name='manage_ward_meeting_attendance'),
    path('ward-meetings/<int:pk>/delete/', views.delete_ward_meeting, name='delete_ward_meeting'),
    
    # Announcement URLs
    path('announcements/', views.announcements_list, name='announcements_list'),
    path('announcements/create/', views.create_announcement, name='create_announcement'),
    path('announcements/<int:pk>/toggle/', views.toggle_announcement, name='toggle_announcement'),
    path('announcements/<int:pk>/delete/', views.delete_announcement, name='delete_announcement'),
    
    # Trusted Reporter Management (President & Media Director only)
    path('trusted-reporters/', views.trusted_reporters_list, name='trusted_reporters_list'),
    path('trusted-reporters/<int:user_id>/promote-community/', views.promote_to_community_reporter, name='promote_to_community_reporter'),
    path('trusted-reporters/<int:user_id>/promote-trusted/', views.promote_to_trusted_reporter, name='promote_to_trusted_reporter'),
    path('trusted-reporters/<int:user_id>/revoke/', views.revoke_trusted_reporter, name='revoke_trusted_reporter'),
    
    # Community Reports Review Workflow
    path('community-report-review/<int:report_id>/', views.community_report_review, name='community_report_review'),
    
    # Hub Management URLs (Opportunities, Initiatives, Advocacy)
    path('manage-opportunities/', views.manage_opportunities, name='manage_opportunities'),
    path('manage-opportunities/create/', views.create_opportunity, name='create_opportunity'),
    path('manage-opportunities/<int:pk>/edit/', views.edit_opportunity, name='edit_opportunity'),
    path('manage-opportunities/<int:pk>/delete/', views.delete_opportunity, name='delete_opportunity'),
    path('manage-opportunities/reports/<int:report_id>/action/', views.opportunity_report_action, name='opportunity_report_action'),
    
    path('manage-initiatives/', views.manage_community_initiatives, name='manage_community_initiatives'),
    path('manage-initiatives/create/', views.create_community_initiative, name='create_community_initiative'),
    path('manage-initiatives/<int:pk>/edit/', views.edit_community_initiative, name='edit_community_initiative'),
    path('manage-initiatives/<int:pk>/delete/', views.delete_community_initiative, name='delete_community_initiative'),
    
    path('manage-advocacy/', views.manage_advocacy_campaigns, name='manage_advocacy_campaigns'),
    path('manage-advocacy/create/', views.create_advocacy_campaign, name='create_advocacy_campaign'),
    path('manage-advocacy/<int:pk>/edit/', views.edit_advocacy_campaign, name='edit_advocacy_campaign'),
    path('manage-advocacy/<int:pk>/delete/', views.delete_advocacy_campaign, name='delete_advocacy_campaign'),
    path('manage-advocacy/<int:pk>/activities/', views.manage_advocacy_activities, name='manage_advocacy_activities'),
    path('manage-advocacy/<int:pk>/activities/<int:activity_id>/delete/', views.delete_advocacy_activity, name='delete_advocacy_activity'),
    
    path('patrons/', views.manage_patrons, name='manage_patrons'),
    path('patrons/create/', views.create_patron, name='create_patron'),
    path('patrons/<int:pk>/edit/', views.edit_patron, name='edit_patron'),
    path('patrons/<int:pk>/delete/', views.delete_patron, name='delete_patron'),

    # Member Voice Tasks (§40)
    path('voice-tasks/', voice_task_views.voice_tasks, name='voice_tasks'),
    path('voice-tasks/<int:pk>/complete/', voice_task_views.voice_task_complete, name='voice_task_complete'),
    path('voice-tasks/overview/', voice_task_views.voice_task_overview, name='voice_task_overview'),
    path('voice-tasks/overview/<int:pk>/invalidate/', voice_task_views.voice_task_invalidate, name='voice_task_invalidate'),
    path('voice-tasks/overview/<int:pk>/report/', voice_task_views.voice_task_report, name='voice_task_report'),
]
