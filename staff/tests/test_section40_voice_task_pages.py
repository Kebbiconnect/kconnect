"""§40 Member Voice Task — website pages (owner, 6 Dec 2026).

Pins: task creation is Director of Media only; the member's My Tasks
page renders exactly the action buttons the task carries; completing
a task shows Completed and 1 point; the tier overview is scoped to
the viewer's area; a ward leader's report for a closed task reaches
the LGA Network Lead once only; the ICT performance page is for the
assigned holder only; quick actions include My Tasks for everyone.
"""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import IctAdminAssignment, Report, VoiceTask
from core.services import voice_tasks as svc
from editorial.tests.helpers import general_member, make_user, media_director
from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import User
from staff.quick_actions import actions_for

FUTURE = (timezone.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')
PAST = timezone.now() - timedelta(days=1)


def make_task(creator, actions=None, title='Page task', closes_at=None):
    return VoiceTask.objects.create(
        title=title, post_url='https://www.facebook.com/kpn/posts/9',
        actions=actions if actions is not None else ['SHARE'],
        closes_at=closes_at or timezone.now() + timedelta(days=3),
        created_by=creator)


class TaskCreatePageTests(TestCase):
    def setUp(self):
        self.director = media_director('pg_director')
        self.president = make_user('pg_president', title='President')
        self.member = general_member('pg_member')

    def test_create_page_forbidden_for_president_and_member(self):
        for user in (self.president, self.member):
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse('editorial:task_new')).status_code,
                403, user.username)
            self.assertEqual(
                self.client.get(reverse('editorial:task_list')).status_code,
                403, user.username)

    def test_create_page_ok_for_director(self):
        self.client.force_login(self.director)
        self.assertEqual(
            self.client.get(reverse('editorial:task_new')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('editorial:task_list')).status_code, 200)

    def test_director_creates_one_action_task(self):
        self.client.force_login(self.director)
        response = self.client.post(reverse('editorial:task_new'), {
            'title': 'Share the jobs post',
            'post_url': 'https://www.facebook.com/kpn/posts/42',
            'closes_at': FUTURE,
            'action_share': 'on',
        })
        self.assertEqual(response.status_code, 302, response.content)
        task = VoiceTask.objects.get()
        self.assertEqual(task.actions, ['SHARE'])
        self.assertEqual(task.created_by, self.director)


class MyTasksPageTests(TestCase):
    def setUp(self):
        self.director = media_director('mt_director')
        self.member = general_member('mt_member')
        self.client.force_login(self.member)

    def page(self):
        response = self.client.get(reverse('staff:voice_tasks'))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_one_action_task_renders_exactly_one_button(self):
        make_task(self.director, actions=['SHARE'])
        html = self.page()
        self.assertEqual(html.count('>Share</a>'), 1)
        self.assertNotIn('>Comment</a>', html)
        self.assertNotIn('>Like</a>', html)
        self.assertIn('facebook.com/sharer/sharer.php?u=', html)

    def test_two_action_task_renders_both_buttons(self):
        make_task(self.director, actions=['SHARE', 'LIKE'])
        html = self.page()
        self.assertEqual(html.count('>Share</a>'), 1)
        self.assertEqual(html.count('>Like</a>'), 1)
        self.assertNotIn('>Comment</a>', html)

    def test_complete_flow_shows_completed_and_one_point(self):
        task = make_task(self.director, actions=['SHARE'])
        response = self.client.post(
            reverse('staff:voice_task_complete', args=[task.pk]))
        self.assertEqual(response.status_code, 302)
        html = self.page()
        self.assertIn('Completed', html)
        self.assertIn('My points:</strong> 1', html)
        self.assertEqual(svc.points_for(self.member), 1)


class OverviewAndReportTests(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name='PG Zone')
        self.lga = LGA.objects.create(name='PG LGA', zone=self.zone)
        self.ward_a = Ward.objects.create(name='PG Ward A', lga=self.lga)
        self.ward_b = Ward.objects.create(name='PG Ward B', lga=self.lga)
        self.director = media_director('or_director')
        self.ward_lead = self.mk(
            'or_ward_lead', 'Ward Community Lead', 'WARD', 'WARD',
            self.ward_a, 'Wanda Lead')
        self.lga_lead = self.mk(
            'or_lga_lead', 'LGA Network Lead', 'LGA', 'LGA',
            None, 'Larry Lead')
        self.member_a = self.mk(
            'or_member_a', None, 'STATE', 'GENERAL', self.ward_a, 'Alpha A')
        self.member_b = self.mk(
            'or_member_b', None, 'STATE', 'GENERAL', self.ward_b, 'Beta B')

    def mk(self, username, title, tier, role, ward, first_name):
        rd = None
        if title:
            rd, _ = RoleDefinition.objects.get_or_create(
                title=title, tier=tier, defaults={'seat_number': 1})
        return User.objects.create_user(
            username=username, phone=username, role=role, status='VERIFIED',
            role_definition=rd, zone=self.zone, lga=self.lga, ward=ward,
            first_name=first_name)

    def test_ward_leader_sees_only_his_ward(self):
        make_task(self.director)
        self.client.force_login(self.ward_lead)
        response = self.client.get(reverse('staff:voice_task_overview'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('Alpha A', html)
        self.assertNotIn('Beta B', html)

    def test_general_member_overview_forbidden(self):
        self.client.force_login(self.member_a)
        self.assertEqual(
            self.client.get(reverse('staff:voice_task_overview')).status_code,
            403)

    def test_report_reaches_lga_lead_once(self):
        task = make_task(self.director, title='Closed drive')
        svc.complete_task(self.member_a, task)
        # The member completed it while open; the task has since closed.
        task.closes_at = PAST
        task.save(update_fields=['closes_at'])
        self.client.force_login(self.ward_lead)
        response = self.client.post(
            reverse('staff:voice_task_report', args=[task.pk]))
        self.assertEqual(response.status_code, 302)
        report = Report.objects.get(submitted_by=self.ward_lead)
        self.assertEqual(report.submitted_to, self.lga_lead)
        self.assertEqual(report.title, 'Voice Task Report: Closed drive')
        self.assertIn('Task: Closed drive', report.content)
        self.assertIn('Members: 2', report.content)
        self.assertIn('Completed: 1', report.content)
        self.assertIn('Not completed: 1', report.content)
        # A second send is refused as a duplicate.
        self.client.post(reverse('staff:voice_task_report', args=[task.pk]))
        self.assertEqual(
            Report.objects.filter(submitted_by=self.ward_lead).count(), 1)


class IctPerformancePageTests(TestCase):
    def setUp(self):
        self.director = media_director('ict_director')
        self.member = general_member('ict_member')
        Zone.objects.create(name='ICT Zone')
        zone = Zone.objects.get(name='ICT Zone')
        LGA.objects.create(name='ICT LGA', zone=zone)

    def test_non_holder_is_redirected(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse('core:ict_task_performance'))
        self.assertEqual(response.status_code, 302)

    def test_holder_sees_lga_rows(self):
        assignment, _ = IctAdminAssignment.objects.get_or_create(pk=1)
        assignment.user = self.director
        assignment.save()
        self.client.force_login(self.director)
        response = self.client.get(reverse('core:ict_task_performance'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'ICT LGA')
        self.assertContains(response, 'Editorial Test LGA')


class QuickActionTests(TestCase):
    def test_general_member_actions_include_my_tasks(self):
        member = general_member('qa_member')
        keys = {a['key'] for a in actions_for(member)}
        self.assertIn('my_tasks', keys)
