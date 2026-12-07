"""Concise dashboard shortcuts, filtered by existing web permissions."""
from django.urls import reverse
from leadership.access import is_verified, role_title, has_full_access, can_access_member_directory
from leadership.capabilities import capabilities_for

def actions_for(user):
    if not is_verified(user):
        return []
    caps = set(capabilities_for(user))
    title = role_title(user)
    full = has_full_access(user)
    actions = []
    def add(key, label, icon, route, allowed=True):
        if allowed:
            actions.append({'key': key, 'label': label, 'icon': icon, 'url': reverse(route)})
    # Functional shortcuts precede common tools. Web-only title checks mirror
    # their existing decorators; API capabilities never grant extra web access.
    add('applications', 'Applications', 'user-check', 'staff:approve_members', 'REVIEW_APPLICANTS' in caps)
    add('editorial', 'Review articles', 'newspaper', 'campaigns:approval_queue', 'REVIEW_ARTICLES' in caps)
    # §31: Community Voice management lives in the Editorial Assistant;
    # the gate mirrors editorial.access.EDITORS exactly.
    add('voice_posts', 'Community Voice', 'microphone', 'editorial:voice_list', title in {'Director of Media & Communications', 'Assistant Director of Media & Communications', 'President', 'General Secretary'})
    # §32 Decision 1: finance-writing surfaces belong to the finance titles only — no full-access pass.
    add('donations', 'Donations', 'receipt', 'donations:treasurer_donations', title == 'Director of Finance')
    # §32 W-06: the Finance Operations Officer records verified donations;
    # this queue (status VERIFIED, awaiting recording) is his shortcut.
    add('donations_to_record', 'Donations to record', 'receipt', 'donations:financial_secretary_donations', title == 'Finance Operations Officer')
    add('expenses', 'Expenses', 'wallet', 'donations:expenses_list', title == 'Finance Operations Officer')
    add('financial_reports', 'Financial reports', 'chart-line', 'donations:financial_reports', title == 'Finance Operations Officer')
    add('audit', 'Prepare audit', 'clipboard-check', 'staff:create_audit_report', 'MANAGE_AUDIT_REPORTS' in caps)
    add('legal', 'Legal review', 'balance-scale', 'staff:legal_review_queue', 'LEGAL_REVIEW' in caps)
    add('events_create', 'Create event', 'calendar-plus', 'events:create_event', 'MANAGE_EVENTS' in caps)
    add('minutes', 'Meeting minutes', 'file-alt', 'events:all_meeting_minutes', 'EDIT_MINUTES' in caps)
    # §32 W-05: programme shortcuts follow capabilities, not full access.
    add('women', 'Women’s programmes', 'users', 'staff:womens_programs_list', 'MANAGE_PROGRAMS_WOMEN' in caps)
    # §31 audit: the women members list page existed with no link to it.
    add('women_members', 'Women members', 'female', 'staff:women_members', full or title in {"Director of Women's Development", "Assistant Director of Women's Development"})
    # §31 audit: the Vice President's own directory and disciplinary
    # review pages existed with no link to them.
    add('vp_directory', 'Staff directory (VP)', 'address-book', 'staff:vice_president_staff_directory', title == 'Vice President')
    add('vp_discipline', 'Disciplinary review (VP)', 'gavel', 'staff:vice_president_disciplinary_review', title == 'Vice President')
    add('youth', 'Youth programmes', 'graduation-cap', 'staff:youth_programs_list', 'MANAGE_PROGRAMS_YOUTH' in caps)
    add('welfare', 'Welfare programmes', 'hands-helping', 'staff:welfare_programs_list', 'MANAGE_PROGRAMS_WELFARE' in caps)
    add('faq', 'Manage FAQ', 'question-circle', 'staff:faq_list', 'MANAGE_FAQ' in caps)
    add('outreach', 'Partnerships', 'handshake', 'staff:outreach_list', 'MANAGE_OUTREACH' in caps)
    add('ward_meetings', 'Ward meetings', 'calendar-check', 'staff:ward_meetings_list', bool(getattr(user, 'ward_id', None)) and (full or title in {'Ward Community Lead', 'Ward Administrative Officer', 'Ward Programmes Officer'}))
    add('mobilization', 'Mobilization', 'users', 'staff:member_mobilization', title in {'President','Director of Community Engagement','Assistant Director of Community Engagement','LGA Community Engagement Officer','Senatorial Director','LGA Network Lead','Ward Community Lead'})
    add('reports', 'Review reports', 'file-alt', 'staff:view_reports', bool(caps & {'REVIEW_REPORTS','OVERSIGHT_REPORTS'}))
    add('submit_report', 'Submit report', 'paper-plane', 'core:submit_report', 'SUBMIT_REPORTS' in caps)
    add('upload', 'Upload media', 'camera', 'media:create_media', 'UPLOAD_MEDIA' in caps)
    # §32 Decision 3: the Members shortcut follows the directory rules, not VIEW_MEMBERS alone.
    add('members', 'Members', 'users', 'staff:my_jurisdiction_members', 'VIEW_MEMBERS' in caps and can_access_member_directory(user))
    add('articles', 'Write article', 'pen', 'campaigns:create_campaign', 'WRITE_ARTICLES' in caps)
    add('my_articles', 'My Articles', 'folder-open', 'campaigns:my_articles', 'WRITE_ARTICLES' in caps)
    add('opportunities_manage', 'Manage opportunities', 'briefcase', 'staff:manage_opportunities', 'MANAGE_HUBS' in caps)
    add('community_manage', 'Community hub', 'hands-helping', 'staff:manage_community_initiatives', 'MANAGE_HUBS' in caps)
    add('advocacy_manage', 'Advocacy hub', 'vote-yea', 'staff:manage_advocacy_campaigns', 'MANAGE_HUBS' in caps)
    add('patrons', 'Patrons', 'crown', 'staff:manage_patrons', 'MANAGE_PATRONS' in caps)
    add('reporters', 'Trusted reporters', 'user-shield', 'staff:trusted_reporters_list', 'MANAGE_REPORTERS' in caps)
    add('staff', 'Staff directory', 'users-cog', 'staff:manage_staff', 'STAFF_VIEW' in caps and can_access_member_directory(user))
    add('discipline', 'Discipline', 'gavel', 'staff:disciplinary_actions', 'VIEW_DISCIPLINE' in caps)
    # §32 Decision 3: the export surface is President-only (and logged), even though EXPORT_MEMBERS remains in the Media Director's capability set per Decision 1.
    add('export', 'Export members', 'file-csv', 'staff:export_members_csv', 'EXPORT_MEMBERS' in caps and title == 'President')
    # §31 audit: the PDF export endpoint existed with no link to it.
    add('export_pdf', 'Export members (PDF)', 'file-pdf', 'staff:export_members_pdf', 'EXPORT_MEMBERS' in caps and title == 'President')
    add('all_articles', 'All articles', 'list', 'campaigns:all_campaigns', 'ALL_ARTICLES' in caps)
    add('review_media', 'Review media', 'check-double', 'media:review_media', 'REVIEW_MEDIA' in caps)
    # §32 W-06: exactly ONE Announcements shortcut; creation lives on that page.
    add('announcements', 'Announcements', 'bullhorn', 'staff:announcements_list', 'CREATE_ANNOUNCEMENT' in caps)
    add('my_reports', 'My reports', 'file-alt', 'staff:view_reports', 'SUBMIT_REPORTS' in caps)
    add('profile', 'My profile', 'user-circle', 'staff:profile')
    add('opportunities', 'Opportunities', 'briefcase', 'core:opportunities')
    add('newsroom', 'Newsroom', 'newspaper', 'campaigns:newsroom')
    add('calendar', 'Event calendar', 'calendar', 'events:event_calendar')
    add('rankings', 'Network rankings', 'trophy', 'core:network_rankings')
    # §40: Member Voice Tasks — every verified member gets My Tasks;
    # the overview follows the tier scope, task creation the Media Director.
    add('my_tasks', 'My Tasks', 'tasks', 'staff:voice_tasks')
    add('task_overview', 'Task overview', 'clipboard-check', 'staff:voice_task_overview', user.role in {'WARD','LGA','ZONAL'} or title in {'President','Director of Monitoring & Compliance'})
    add('create_task', 'Create task', 'bullhorn', 'editorial:task_new', title == 'Director of Media & Communications')
    priority = {
        'President': ['applications','reports','announcements','members'],
        'Director of Media & Communications': ['my_articles','editorial','articles','announcements'],
        'Assistant Director of Media & Communications': ['my_articles','editorial','articles','upload'],
        'Vice President': ['members','reports','announcements','calendar'],
        'Director of Finance': ['donations','announcements','members','calendar'],
        'Finance Operations Officer': ['donations_to_record','expenses','financial_reports','announcements'],
    }.get(title, [])
    return sorted(actions, key=lambda a: priority.index(a['key']) if a['key'] in priority else len(priority) + actions.index(a))
