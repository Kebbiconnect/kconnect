"""§40 Member Voice Task — backend rules (owner, 6 Dec 2026).

Points (1 per completed task, executives excluded, invalidation
removes the point), the per-task action selection, Highest Engagers
(Top 100, 5 point minimum, first-to-reach wins ties), the two
reminders (halfway + last day, none after completion, idempotent),
and the notification allow-list at the central door.
"""
import io
import re
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core.models import (Notification, VoiceCompletion, VoiceTask,
                         VoiceTaskReminder)
from core.notifications import notify, notify_all_members, notify_many
from core.services import voice_tasks as svc
from editorial.tests.helpers import general_member, make_user, media_director


def make_task(creator, title='Task', actions=None, window_days=4, **kw):
    return VoiceTask.objects.create(
        title=title, post_url='https://www.facebook.com/kpn/posts/1',
        actions=actions if actions is not None else ['SHARE'],
        closes_at=timezone.now() + timedelta(days=window_days),
        created_by=creator, **kw)


class VoiceTaskActionSelectionTests(TestCase):
    def setUp(self):
        self.director = media_director()

    def _clean(self, actions):
        task = VoiceTask(
            title='T', post_url='https://www.facebook.com/kpn/posts/1',
            actions=actions, closes_at=timezone.now() + timedelta(days=2),
            created_by=self.director)
        task.full_clean()
        return task

    def test_one_action_task_is_valid(self):
        self.assertEqual(self._clean(['SHARE']).actions, ['SHARE'])
        self.assertEqual(self._clean(['COMMENT']).actions, ['COMMENT'])

    def test_two_action_tasks_are_valid(self):
        self.assertEqual(self._clean(['SHARE', 'COMMENT']).actions,
                         ['SHARE', 'COMMENT'])
        self.assertEqual(self._clean(['LIKE', 'SHARE']).actions,
                         ['SHARE', 'LIKE'])

    def test_no_action_is_rejected(self):
        with self.assertRaises(Exception):
            self._clean([])

    def test_three_actions_are_rejected(self):
        with self.assertRaises(Exception):
            self._clean(['SHARE', 'COMMENT', 'LIKE'])

    def test_unknown_action_is_rejected(self):
        with self.assertRaises(Exception):
            self._clean(['SHARE', 'POKE'])


class VoiceTaskPointsTests(TestCase):
    def setUp(self):
        self.director = media_director()
        self.member = general_member('m1')
        self.executive = make_user('exec1', title='President')
        self.task = make_task(self.director)

    def test_completed_task_is_one_point(self):
        svc.complete_task(self.member, self.task)
        self.assertEqual(svc.points_for(self.member), 1)

    def test_completion_is_idempotent(self):
        svc.complete_task(self.member, self.task)
        svc.complete_task(self.member, self.task)
        self.assertEqual(VoiceCompletion.objects.filter(
            user=self.member, task=self.task).count(), 1)
        self.assertEqual(svc.points_for(self.member), 1)

    def test_two_action_task_still_one_point(self):
        task2 = make_task(self.director, title='Two',
                          actions=['SHARE', 'LIKE'])
        svc.complete_task(self.member, task2)
        self.assertEqual(svc.points_for(self.member), 1)

    def test_executive_earns_no_points_but_record_is_kept(self):
        svc.complete_task(self.executive, self.task)
        self.assertEqual(svc.points_for(self.executive), 0)
        self.assertTrue(VoiceCompletion.objects.filter(
            user=self.executive, task=self.task, is_valid=True).exists())
        self.assertIsNone(svc.rank_for(self.executive))

    def test_invalidation_removes_the_point(self):
        completion, _ = svc.complete_task(self.member, self.task)
        svc.invalidate_completion(self.director, completion)
        self.assertEqual(svc.points_for(self.member), 0)

    def test_closed_task_cannot_be_completed(self):
        closed = make_task(self.director, title='Closed', window_days=-1)
        with self.assertRaises(svc.VoiceTaskError):
            svc.complete_task(self.member, closed)


class HighestEngagersTests(TestCase):
    def setUp(self):
        self.director = media_director()
        self.tasks = [make_task(self.director, title=f'T{i}')
                      for i in range(6)]

    def _complete(self, user, count):
        for task in self.tasks[:count]:
            svc.complete_task(user, task)

    def test_below_five_points_not_on_the_list(self):
        member = general_member('low')
        self._complete(member, 4)
        self.assertEqual(svc.points_for(member), 4)
        self.assertNotIn(member.pk,
                         [r['user'].pk for r in svc.top_engagers()])

    def test_five_points_enters_the_list(self):
        member = general_member('five')
        self._complete(member, 5)
        rows = svc.top_engagers()
        self.assertIn(member.pk, [r['user'].pk for r in rows])
        row = [r for r in rows if r['user'].pk == member.pk][0]
        self.assertEqual(row['points'], 5)
        self.assertEqual(row['rank'], 1)

    def test_executive_never_on_the_list(self):
        executive = make_user('exec2', title='Vice President')
        self._complete(executive, 6)
        self.assertNotIn(executive.pk,
                         [r['user'].pk for r in svc.top_engagers()])

    def test_tie_broken_by_who_reached_the_points_first(self):
        first = general_member('first')
        second = general_member('second')
        self._complete(first, 5)
        self._complete(second, 5)
        # Backdate all of second's completions: its 5th (the moment it
        # reached 5 points) then predates first's 5th.
        VoiceCompletion.objects.filter(user=second).update(
            completed_at=timezone.now() - timedelta(days=1))
        rows = svc.top_engagers()
        self.assertEqual([r['user'].pk for r in rows],
                         [second.pk, first.pk])


class VoiceTaskReminderTests(TestCase):
    def setUp(self):
        self.director = media_director()
        self.member = general_member('r1')
        self.other = general_member('r2')

    def _task_with_window(self, start_offset_days, window_days):
        task = make_task(self.director, window_days=window_days)
        created = timezone.now() - timedelta(days=start_offset_days)
        VoiceTask.objects.filter(pk=task.pk).update(
            created_at=created,
            closes_at=created + timedelta(days=window_days))
        task.refresh_from_db()
        return task

    def test_no_reminder_before_halfway(self):
        self._task_with_window(start_offset_days=1, window_days=4)
        summary = svc.send_due_reminders()
        self.assertEqual(summary['sent'], 0)

    def test_halfway_reminder_goes_to_unfinished_members_only(self):
        task = self._task_with_window(start_offset_days=4, window_days=6)
        svc.complete_task(self.member, task)
        summary = svc.send_due_reminders()
        # The other member and the Director (also a task recipient)
        # are reminded; the member who completed is not.
        self.assertEqual(summary['sent'], 2)
        self.assertTrue(VoiceTaskReminder.objects.filter(
            task=task, user=self.other, stage=1).exists())
        self.assertFalse(VoiceTaskReminder.objects.filter(
            task=task, user=self.member).exists())
        self.assertTrue(Notification.objects.filter(
            user=self.other, event='TASK_REMINDER').exists())

    def test_exactly_two_reminders_and_idempotent(self):
        task = self._task_with_window(start_offset_days=4, window_days=6)
        first = svc.send_due_reminders()
        self.assertEqual(first['sent'], 3)  # all 3 verified users, stage 1
        second = svc.send_due_reminders()
        self.assertEqual(second['sent'], 0)  # nothing double-fires
        # Move into the last day: stage 2 becomes due.
        VoiceTask.objects.filter(pk=task.pk).update(
            closes_at=timezone.now() + timedelta(hours=12))
        third = svc.send_due_reminders()
        self.assertEqual(third['sent'], 3)
        fourth = svc.send_due_reminders()
        self.assertEqual(fourth['sent'], 0)
        self.assertEqual(VoiceTaskReminder.objects.filter(task=task).count(), 6)
        self.assertEqual(Notification.objects.filter(
            event='TASK_REMINDER').count(), 6)

    def test_no_reminders_after_closing(self):
        task = self._task_with_window(start_offset_days=5, window_days=4)
        summary = svc.send_due_reminders()
        self.assertEqual(summary['sent'], 0)

    def test_no_reminder_after_completion(self):
        task = self._task_with_window(start_offset_days=3.5, window_days=4)
        svc.complete_task(self.member, task)
        svc.complete_task(self.other, task)
        svc.complete_task(self.director, task)
        summary = svc.send_due_reminders()
        self.assertEqual(summary['sent'], 0)

    def test_management_command_runs(self):
        self._task_with_window(start_offset_days=4, window_days=6)
        call_command('send_voice_task_reminders')
        self.assertEqual(VoiceTaskReminder.objects.count(), 3)


class VoiceTaskReminderTriggerTests(TestCase):
    """The production trigger (§40 follow-up, owner 6 Dec 2026).

    Reminders fire because the kpn-intelligence GitHub Actions
    workflow runs ``manage.py send_voice_task_reminders`` as a step
    on its existing 30-minute tick — the same way the intelligence
    cycle's own tests invoke ``run_intelligence``. These tests drive
    that exact entry point the way the tick does (the bare command,
    repeatedly) and pin the wiring in the workflow file itself.
    """

    def setUp(self):
        self.director = media_director()
        self.member = general_member('t1')
        self.other = general_member('t2')

    def _task_with_window(self, start_offset_days, window_days):
        task = make_task(self.director, window_days=window_days)
        created = timezone.now() - timedelta(days=start_offset_days)
        VoiceTask.objects.filter(pk=task.pk).update(
            created_at=created,
            closes_at=created + timedelta(days=window_days))
        task.refresh_from_db()
        return task

    def _tick(self):
        out = io.StringIO()
        call_command('send_voice_task_reminders', stdout=out)
        return out.getvalue()

    def test_tick_sends_due_reminders_exactly_once(self):
        task = self._task_with_window(start_offset_days=4, window_days=6)
        svc.complete_task(self.member, task)
        first = self._tick()
        # Non-completers only: the other member and the Director.
        self.assertEqual(
            VoiceTaskReminder.objects.filter(task=task).count(), 2)
        self.assertEqual(
            Notification.objects.filter(event='TASK_REMINDER').count(), 2)
        self.assertFalse(VoiceTaskReminder.objects.filter(
            task=task, user=self.member).exists())
        self.assertIn('2 sent', first)
        # The next tick, 30 minutes later, sends nothing new.
        second = self._tick()
        self.assertEqual(
            VoiceTaskReminder.objects.filter(task=task).count(), 2)
        self.assertEqual(
            Notification.objects.filter(event='TASK_REMINDER').count(), 2)
        self.assertIn('0 sent', second)

    def test_tick_sends_last_day_reminder_once(self):
        task = self._task_with_window(start_offset_days=4, window_days=6)
        self._tick()  # halfway stage
        VoiceTask.objects.filter(pk=task.pk).update(
            closes_at=timezone.now() + timedelta(hours=12))
        self._tick()  # last-day stage
        self.assertEqual(VoiceTaskReminder.objects.filter(
            task=task, stage=2).count(), 3)
        self._tick()
        self.assertEqual(
            VoiceTaskReminder.objects.filter(task=task).count(), 6)

    def test_tick_ignores_closed_tasks(self):
        self._task_with_window(start_offset_days=5, window_days=4)
        self._tick()
        self.assertEqual(VoiceTaskReminder.objects.count(), 0)
        self.assertEqual(
            Notification.objects.filter(event='TASK_REMINDER').count(), 0)

    def test_workflow_wires_reminders_on_the_intelligence_tick(self):
        workflow = (Path(settings.BASE_DIR) / '.github' / 'workflows'
                    / 'kpn-intelligence.yml').read_text()
        self.assertIn('python manage.py send_voice_task_reminders',
                      workflow)
        # Same 30-minute tick and same enabling variable as the
        # intelligence cycle; no new scheduler variable or secret
        # was introduced for reminders.
        self.assertIn("cron: '*/30 * * * *'", workflow)
        variables = set(re.findall(r'vars\.(KPN_[A-Z_]+)', workflow))
        self.assertEqual(variables, {'KPN_INTELLIGENCE_SCHEDULE_ENABLED'})


class NotificationAllowListTests(TestCase):
    def setUp(self):
        self.member = general_member('n1')

    def test_news_event_is_dropped(self):
        self.assertIsNone(notify(self.member, title='t', message='m',
                                 event='NEW_ARTICLE'))
        self.assertEqual(Notification.objects.count(), 0)

    def test_opportunity_and_voice_events_are_dropped(self):
        self.assertEqual(notify_many([self.member], title='t', message='m',
                                     event='NEW_OPPORTUNITY'), [])
        self.assertEqual(notify_many([self.member], title='t', message='m',
                                     event='NEW_VOICE'), [])
        self.assertEqual(Notification.objects.count(), 0)

    def test_notify_all_members_off_for_news(self):
        self.assertEqual(notify_all_members('NEW_ARTICLE', 't', 'm'), [])
        self.assertEqual(Notification.objects.count(), 0)

    def test_staff_alert_events_are_dropped(self):
        for event in ('EDITORIAL_REVIEW', 'COMMUNITY_REPORT_SUBMITTED',
                      'COMMUNITY_REPORT_REVIEWED', 'DISCIPLINE_DECIDED',
                      'INTEL_PROJECT_VERIFIED_ABANDONED', 'NEW_SIGNAL'):
            self.assertIsNone(notify(self.member, title='t', message='m',
                                     event=event), event)
        self.assertEqual(Notification.objects.count(), 0)

    def test_allowed_events_still_notify(self):
        for event in ('TASK_AVAILABLE', 'TASK_REMINDER', 'MEMBER_APPLIED',
                      'MEMBER_APPROVED', 'ANNOUNCEMENT', 'NEW_EVENT',
                      'REPORT_SUBMITTED', 'REPORT_REVIEWED'):
            self.assertIsNotNone(notify(self.member, title='t', message='m',
                                        event=event), event)
        self.assertEqual(Notification.objects.count(), 8)

    def test_task_creation_notifies_all_members(self):
        director = media_director()
        task = make_task(director)
        svc.notify_task_created(task)
        self.assertTrue(Notification.objects.filter(
            user=self.member, event='TASK_AVAILABLE',
            target_id=task.pk).exists())
