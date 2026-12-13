"""§32 W-02 / Decision 2: discipline rebuilt on one shared service.

Covers every Decision 2 row: area+rank-limited proposal, State-officer
subjects, barred subjects (self / website administrator / President),
same-tier-or-upward guidance, decider rules (incl. President-proposed,
Vice-President-subject on hold), no self-decision, warnings decided like
everything else, rejection kept with reason/maker/time, one decision
only, member status applied only on approval, the visibility matrix,
legal-advice bars, and the feature flag.

§40 UPDATE (owner, 6 Dec 2026): DISCIPLINE_DECIDED is not on the
notification allow-list in core/notifications.py, so a decision no
longer sends the subject an in-app notification; the decision record
(reason, maker, time) is unchanged and is what the tests below assert.
"""
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from core.models import Notification
from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import DisciplinaryAction, User

API = '/api/v1/'
GUIDANCE_MARKER = 'Director of Legal Affairs & Ethics'


def svc():
    from staff.services import discipline
    return discipline


def make_role(title, tier, seat):
    return RoleDefinition.objects.create(title=title, tier=tier, seat_number=seat)


class DisciplineFixtures(TestCase):
    def setUp(self):
        self.zone_a = Zone.objects.create(name='D2 Zone A')
        self.zone_b = Zone.objects.create(name='D2 Zone B')
        self.lga_a = LGA.objects.create(name='D2 LGA A', zone=self.zone_a)
        self.lga_b = LGA.objects.create(name='D2 LGA B', zone=self.zone_b)
        self.ward_a = Ward.objects.create(name='D2 Ward A', lga=self.lga_a)
        self.ward_b = Ward.objects.create(name='D2 Ward B', lga=self.lga_b)
        self.roles = {
            'President': make_role('President', 'STATE', 101),
            'Vice President': make_role('Vice President', 'STATE', 102),
            'General Secretary': make_role('General Secretary', 'STATE', 103),
            'Director of Legal Affairs & Ethics': make_role(
                'Director of Legal Affairs & Ethics', 'STATE', 104),
            'Senatorial Director': make_role('Senatorial Director', 'ZONAL', 101),
            'LGA Network Lead': make_role('LGA Network Lead', 'LGA', 101),
            'LGA Communications Officer': make_role(
                'LGA Communications Officer', 'LGA', 102),
            'Ward Community Lead': make_role('Ward Community Lead', 'WARD', 101),
        }
        self.president = self.make_user('d2_president', 'President')
        self.vp = self.make_user('d2_vp', 'Vice President')
        self.secretary = self.make_user('d2_secretary', 'General Secretary')
        self.legal = self.make_user(
            'd2_legal', 'Director of Legal Affairs & Ethics')
        self.zonal = self.make_user(
            'd2_zonal', 'Senatorial Director', 'ZONAL')
        self.lga_lead = self.make_user('d2_lga_lead', 'LGA Network Lead', 'LGA')
        self.lga_peer = self.make_user(
            'd2_lga_peer', 'LGA Communications Officer', 'LGA')
        self.lga_lead_b = self.make_user(
            'd2_lga_lead_b', 'LGA Network Lead', 'LGA',
            zone=self.zone_b, lga=self.lga_b, ward=self.ward_b)
        self.ward_lead = self.make_user(
            'd2_ward_lead', 'Ward Community Lead', 'WARD')
        self.member_a = self.make_user('d2_member_a', None, 'GENERAL')
        self.member_b = self.make_user(
            'd2_member_b', None, 'GENERAL',
            zone=self.zone_b, lga=self.lga_b, ward=self.ward_b)
        self.admin = User.objects.create_superuser(
            username='d2_webadmin', password='d2-pass', email='a@example.invalid',
            phone='d2-admin')
        self.admin.status = 'VERIFIED'
        self.admin.save(update_fields=['status'])

    def make_user(self, username, title=None, tier='STATE', zone=None,
                  lga=None, ward=None, **kwargs):
        kwargs.setdefault('password', 'd2-pass')
        kwargs.setdefault('phone', username[:20])
        kwargs.setdefault('email', f'{username}@example.invalid')
        return User.objects.create_user(
            username=username, role=tier, status='VERIFIED',
            role_definition=self.roles[title] if title else None,
            zone=zone or self.zone_a, lga=lga or self.lga_a,
            ward=ward or self.ward_a, **kwargs)

    def propose(self, proposer, subject, action_type='SUSPENSION',
                reason='Decision 2 test case'):
        return svc().propose_case(proposer, subject, action_type, reason)

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client


class ProposalRuleTests(DisciplineFixtures):
    def test_lower_tier_in_area_proposal_is_pending(self):
        case = self.propose(self.lga_lead, self.ward_lead)
        self.assertEqual(case.status, 'PENDING')
        self.assertFalse(case.is_approved)
        self.assertIsNone(case.decided_by)

    def test_warning_is_not_auto_approved(self):
        case = self.propose(self.lga_lead, self.member_a, 'WARNING')
        self.assertEqual(case.status, 'PENDING')
        self.assertFalse(case.is_approved)
        self.assertIsNone(case.approved_by)

    def test_outside_area_proposal_creates_no_case(self):
        with self.assertRaises(svc().DisciplineError):
            self.propose(self.lga_lead, self.member_b)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_upward_proposal_gives_guidance_and_no_case(self):
        with self.assertRaises(svc().DisciplineError) as ctx:
            self.propose(self.ward_lead, self.lga_lead)
        self.assertIn(GUIDANCE_MARKER, ctx.exception.message)
        self.assertIn('not yet available', ctx.exception.message)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_same_tier_proposal_gives_guidance_and_no_case(self):
        with self.assertRaises(svc().DisciplineError) as ctx:
            self.propose(self.lga_lead, self.lga_peer)
        self.assertIn(GUIDANCE_MARKER, ctx.exception.message)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_self_case_barred(self):
        with self.assertRaises(svc().DisciplineError):
            self.propose(self.lga_lead, self.lga_lead)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_superuser_subject_barred(self):
        with self.assertRaises(svc().DisciplineError):
            self.propose(self.president, self.admin)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_president_subject_barred(self):
        with self.assertRaises(svc().DisciplineError):
            self.propose(self.vp, self.president)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_state_officer_subject_only_president_or_vp(self):
        with self.assertRaises(svc().DisciplineError) as ctx:
            self.propose(self.lga_lead, self.secretary)
        self.assertIn(GUIDANCE_MARKER, ctx.exception.message)
        with self.assertRaises(svc().DisciplineError):
            self.propose(self.secretary, self.vp)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)
        by_president = self.propose(self.president, self.secretary)
        by_vp = self.propose(self.vp, self.secretary, 'WARNING')
        self.assertEqual(by_president.status, 'PENDING')
        self.assertEqual(by_vp.status, 'PENDING')

    def test_general_member_cannot_propose(self):
        with self.assertRaises(svc().DisciplineError):
            self.propose(self.member_a, self.member_b)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)


class WebProposalTests(DisciplineFixtures):
    def test_forged_post_against_president_shows_guidance_no_case(self):
        self.client.force_login(self.lga_lead)
        response = self.client.post(reverse('staff:create_disciplinary_action'), {
            'user': self.president.pk, 'action_type': 'SUSPENSION',
            'reason': 'Forged target'}, follow=True)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)
        # A complaint about the President is handled outside the platform.
        self.assertContains(response, 'handled outside the platform')

    def test_forged_post_same_tier_shows_confidential_guidance(self):
        self.client.force_login(self.lga_lead)
        response = self.client.post(reverse('staff:create_disciplinary_action'), {
            'user': self.lga_peer.pk, 'action_type': 'SUSPENSION',
            'reason': 'Forged target'}, follow=True)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)
        # (& is HTML-escaped in the rendered page.)
        self.assertContains(response, 'Director of Legal Affairs &amp; Ethics')
        self.assertContains(response, 'not yet available')

    def test_forged_post_against_superuser_creates_no_case(self):
        self.client.force_login(self.president)
        self.client.post(reverse('staff:create_disciplinary_action'), {
            'user': self.admin.pk, 'action_type': 'SUSPENSION',
            'reason': 'Forged target'})
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_web_create_warning_stays_pending_and_lands_on_own_list(self):
        self.client.force_login(self.lga_lead)
        response = self.client.post(reverse('staff:create_disciplinary_action'), {
            'user': self.member_a.pk, 'action_type': 'WARNING',
            'reason': 'Web warning'})
        self.assertEqual(response.status_code, 302)
        case = DisciplinaryAction.objects.get()
        self.assertEqual(case.status, 'PENDING')
        self.assertFalse(case.is_approved)
        # W-06: a sub-state proposer can open the case list afterwards.
        listing = self.client.get(reverse('staff:disciplinary_actions'))
        self.assertEqual(listing.status_code, 200)
        self.assertIn(case, list(listing.context['actions']))

    def test_form_target_choices_are_service_filtered(self):
        self.client.force_login(self.lga_lead)
        response = self.client.get(reverse('staff:create_disciplinary_action'))
        ids = set(response.context['form'].fields['user'].queryset
                  .values_list('pk', flat=True))
        self.assertIn(self.ward_lead.pk, ids)
        self.assertIn(self.member_a.pk, ids)
        for barred in (self.president.pk, self.admin.pk, self.lga_lead.pk,
                       self.lga_peer.pk, self.member_b.pk, self.secretary.pk):
            self.assertNotIn(barred, ids)


class ApiProposalTests(DisciplineFixtures):
    def test_api_create_uses_service_rules(self):
        client = self.api(self.lga_lead)
        created = client.post(API + 'discipline/', {
            'user': self.ward_lead.pk, 'action_type': 'WARNING',
            'reason': 'API warning'}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.data['status'], 'PENDING')
        self.assertFalse(created.data['is_approved'])

    def test_api_forged_upward_target_returns_guidance_no_case(self):
        client = self.api(self.ward_lead)
        response = client.post(API + 'discipline/', {
            'user': self.lga_lead.pk, 'action_type': 'SUSPENSION',
            'reason': 'Forged upward'}, format='json')
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn(GUIDANCE_MARKER, str(response.data))
        self.assertEqual(DisciplinaryAction.objects.count(), 0)

    def test_api_create_against_superuser_barred(self):
        client = self.api(self.president)
        response = client.post(API + 'discipline/', {
            'user': self.admin.pk, 'action_type': 'SUSPENSION',
            'reason': 'Barred'}, format='json')
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(DisciplinaryAction.objects.count(), 0)


class DecisionRuleTests(DisciplineFixtures):
    def test_president_approval_applies_suspension_and_sends_no_notification(self):
        case = self.propose(self.lga_lead, self.ward_lead)
        decided = svc().decide_case(self.president, case, 'approve', 'Proven.')
        self.assertEqual(decided.status, 'APPROVED')
        self.assertTrue(decided.is_approved)
        self.assertEqual(decided.approved_by, self.president)
        self.assertEqual(decided.decided_by, self.president)
        self.assertIsNotNone(decided.decided_at)
        self.assertEqual(decided.decision_reason, 'Proven.')
        self.ward_lead.refresh_from_db()
        self.assertEqual(self.ward_lead.status, 'SUSPENDED')
        # §40: DISCIPLINE_DECIDED is not on the notification allow-list,
        # so the decision is recorded (with its reason, above) but the
        # subject receives no in-app notification.
        self.assertFalse(
            Notification.objects.filter(user=self.ward_lead).exists())

    def test_rejection_keeps_record_reason_maker_time_and_member(self):
        case = self.propose(self.lga_lead, self.ward_lead)
        decided = svc().decide_case(self.president, case, 'reject', 'Not proven.')
        self.assertEqual(decided.status, 'REJECTED')
        self.assertFalse(decided.is_approved)
        self.assertEqual(decided.decision_reason, 'Not proven.')
        self.assertEqual(decided.decided_by, self.president)
        self.assertIsNotNone(decided.decided_at)
        self.assertTrue(DisciplinaryAction.objects.filter(pk=case.pk).exists())
        self.ward_lead.refresh_from_db()
        self.assertEqual(self.ward_lead.status, 'VERIFIED')
        # §40: no DISCIPLINE_DECIDED notification under the allow-list.
        self.assertFalse(Notification.objects.filter(user=self.ward_lead).exists())

    def test_api_rejection_keeps_record(self):
        case = self.propose(self.lga_lead, self.ward_lead)
        client = self.api(self.president)
        response = client.post(API + f'discipline/{case.pk}/decision/', {
            'decision': 'REJECT', 'reason': 'Insufficient evidence'},
            format='json')
        self.assertEqual(response.status_code, 200, response.content)
        case.refresh_from_db()
        self.assertEqual(case.status, 'REJECTED')
        self.assertEqual(case.decision_reason, 'Insufficient evidence')

    def test_second_decision_refused(self):
        case = self.propose(self.lga_lead, self.ward_lead)
        svc().decide_case(self.president, case, 'approve', 'Done.')
        with self.assertRaises(svc().DisciplineError):
            svc().decide_case(self.president, case, 'reject', 'Again.')
        case.refresh_from_db()
        self.assertEqual(case.status, 'APPROVED')
        client = self.api(self.president)
        response = client.post(API + f'discipline/{case.pk}/decision/', {
            'decision': 'REJECT', 'reason': 'Again.'}, format='json')
        self.assertEqual(response.status_code, 400, response.content)

    def test_proposer_can_never_decide(self):
        case = self.propose(self.secretary, self.ward_lead)
        with self.assertRaises(svc().DisciplineError):
            svc().decide_case(self.secretary, case, 'approve', 'Mine.')
        case.refresh_from_db()
        self.assertEqual(case.status, 'PENDING')

    def test_president_proposed_case_decided_by_vp_not_president(self):
        case = self.propose(self.president, self.member_a, 'WARNING')
        with self.assertRaises(svc().DisciplineError):
            svc().decide_case(self.president, case, 'approve', 'Self.')
        decided = svc().decide_case(self.vp, case, 'approve', 'Reviewed.')
        self.assertEqual(decided.status, 'APPROVED')
        self.member_a.refresh_from_db()
        self.assertEqual(self.member_a.status, 'VERIFIED')  # warning: no change

    def test_president_proposed_case_decided_by_website_admin(self):
        case = self.propose(self.president, self.member_a)
        decided = svc().decide_case(self.admin, case, 'approve', 'Admin review.')
        self.assertEqual(decided.status, 'APPROVED')
        self.member_a.refresh_from_db()
        self.assertEqual(self.member_a.status, 'SUSPENDED')

    def test_admin_decides_president_proposed_case_via_api(self):
        case = self.propose(self.president, self.member_a, 'WARNING')
        client = self.api(self.admin)
        response = client.post(API + f'discipline/{case.pk}/decision/', {
            'decision': 'APPROVE', 'reason': 'Admin review.'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        case.refresh_from_db()
        self.assertEqual(case.status, 'APPROVED')

    def test_vp_subject_president_proposed_is_on_hold(self):
        case = self.propose(self.president, self.vp)
        for decider in (self.president, self.vp, self.admin):
            with self.assertRaises(svc().DisciplineError) as ctx:
                svc().decide_case(decider, case, 'approve', 'Attempt.')
            self.assertIn('on hold', ctx.exception.message.lower())
        case.refresh_from_db()
        self.assertEqual(case.status, 'PENDING')

    def test_vp_subject_decided_by_president_when_others_propose(self):
        # Only the President/VP may propose against a State officer and
        # the VP cannot propose against themself, so build the record
        # directly to exercise the subject-never-decides rule as well.
        case = DisciplinaryAction.objects.create(
            user=self.vp, issued_by=self.lga_lead,
            action_type='WARNING', reason='Direct fixture')
        with self.assertRaises(svc().DisciplineError):
            svc().decide_case(self.vp, case, 'approve', 'Self.')
        decided = svc().decide_case(self.president, case, 'approve', 'Decided.')
        self.assertEqual(decided.status, 'APPROVED')

    def test_unrelated_leader_cannot_decide(self):
        case = self.propose(self.lga_lead, self.ward_lead)
        with self.assertRaises(svc().DisciplineError):
            svc().decide_case(self.secretary, case, 'approve', 'Not mine.')
        case.refresh_from_db()
        self.assertEqual(case.status, 'PENDING')

    def test_dismissal_needs_favourable_legal_advice_then_dismisses(self):
        case = self.propose(self.lga_lead, self.member_a, 'DISMISSAL')
        with self.assertRaises(svc().DisciplineError):
            svc().decide_case(self.president, case, 'approve', 'Too soon.')
        svc().record_legal_advice(self.legal, case, 'Supports dismissal.', True)
        decided = svc().decide_case(self.president, case, 'approve', 'Confirmed.')
        self.assertEqual(decided.status, 'APPROVED')
        self.member_a.refresh_from_db()
        self.assertEqual(self.member_a.status, 'DISMISSED')
        self.assertFalse(self.member_a.is_active)

    def test_web_approve_and_reject_delegate_to_service(self):
        case = self.propose(self.lga_lead, self.ward_lead)
        self.client.force_login(self.president)
        response = self.client.post(
            reverse('staff:approve_disciplinary_action', args=[case.pk]),
            {'decision_reason': 'Web approved.'})
        self.assertEqual(response.status_code, 302)
        case.refresh_from_db()
        self.assertEqual(case.status, 'APPROVED')
        self.assertEqual(case.decision_reason, 'Web approved.')
        other = self.propose(self.lga_lead, self.member_a)
        response = self.client.post(
            reverse('staff:reject_disciplinary_action', args=[other.pk]),
            {'decision_reason': 'Web rejected.'})
        self.assertEqual(response.status_code, 302)
        other.refresh_from_db()
        self.assertEqual(other.status, 'REJECTED')
        self.assertTrue(DisciplinaryAction.objects.filter(pk=other.pk).exists())


class VisibilityTests(DisciplineFixtures):
    def setUp(self):
        super().setUp()
        self.case_by_lga = self.propose(self.lga_lead, self.ward_lead)
        self.case_by_president = self.propose(self.president, self.member_a)
        self.case_about_legal = self.propose(self.president, self.legal, 'WARNING')
        self.case_about_president = DisciplinaryAction.objects.create(
            user=self.president, issued_by=self.lga_lead,
            action_type='WARNING', reason='Direct fixture')

    def visible_ids(self, user):
        return set(svc().visible_cases(user).values_list('pk', flat=True))

    def test_president_vp_legal_see_all_except_cases_about_themselves(self):
        president_ids = self.visible_ids(self.president)
        self.assertIn(self.case_by_lga.pk, president_ids)
        self.assertIn(self.case_about_legal.pk, president_ids)
        self.assertNotIn(self.case_about_president.pk, president_ids)
        legal_ids = self.visible_ids(self.legal)
        self.assertIn(self.case_by_lga.pk, legal_ids)
        self.assertNotIn(self.case_about_legal.pk, legal_ids)
        vp_ids = self.visible_ids(self.vp)
        self.assertIn(self.case_by_lga.pk, vp_ids)
        self.assertIn(self.case_about_president.pk, vp_ids)

    def test_proposer_sees_only_own_cases(self):
        ids = self.visible_ids(self.lga_lead)
        self.assertEqual(ids, {self.case_by_lga.pk, self.case_about_president.pk})

    def test_unrelated_leader_sees_none(self):
        self.assertEqual(self.visible_ids(self.zonal), set())

    def test_api_list_is_visibility_scoped(self):
        client = self.api(self.lga_lead)
        response = client.get(API + 'discipline/')
        self.assertEqual(response.status_code, 200, response.content)
        ids = {row['id'] for row in response.data['results']}
        self.assertEqual(ids, {self.case_by_lga.pk, self.case_about_president.pk})


class LegalAdviceTests(DisciplineFixtures):
    def test_legal_advice_recorded_and_never_decides(self):
        case = self.propose(self.lga_lead, self.member_a, 'DISMISSAL')
        updated = svc().record_legal_advice(
            self.legal, case, 'Lawful process followed.', True)
        self.assertEqual(updated.legal_reviewed_by, self.legal)
        self.assertTrue(updated.legal_approved)
        self.assertEqual(updated.status, 'PENDING')

    def test_legal_proposer_cannot_advise_own_case(self):
        case = self.propose(self.legal, self.member_a, 'WARNING')
        with self.assertRaises(svc().DisciplineError):
            svc().record_legal_advice(self.legal, case, 'My own case.', True)

    def test_legal_subject_cannot_advise_own_case(self):
        case = self.propose(self.president, self.legal, 'WARNING')
        with self.assertRaises(svc().DisciplineError):
            svc().record_legal_advice(self.legal, case, 'About me.', True)

    def test_api_legal_opinion_barred_for_proposer(self):
        case = self.propose(self.legal, self.member_a, 'WARNING')
        client = self.api(self.legal)
        response = client.post(API + f'discipline/{case.pk}/legal-opinion/', {
            'legal_opinion': 'My own case.', 'legal_approved': True},
            format='json')
        self.assertIn(response.status_code, (400, 403), response.content)
        case.refresh_from_db()
        self.assertEqual(case.legal_opinion, '')


@override_settings(KPN_DISCIPLINE_ENABLED=False)
class FeatureFlagTests(DisciplineFixtures):
    def test_flag_off_refuses_create_and_decide_but_lists_work(self):
        case = DisciplinaryAction.objects.create(
            user=self.member_a, issued_by=self.lga_lead,
            action_type='WARNING', reason='Pre-flag fixture')
        with self.assertRaises(svc().DisciplineError) as ctx:
            self.propose(self.lga_lead, self.ward_lead)
        self.assertIn('not open', ctx.exception.message)
        with self.assertRaises(svc().DisciplineError):
            svc().decide_case(self.president, case, 'approve', 'No.')
        client = self.api(self.president)
        created = client.post(API + 'discipline/', {
            'user': self.member_a.pk, 'action_type': 'WARNING',
            'reason': 'Flag off'}, format='json')
        self.assertEqual(created.status_code, 400, created.content)
        listing = client.get(API + 'discipline/')
        self.assertEqual(listing.status_code, 200, listing.content)
        self.client.force_login(self.president)
        web_list = self.client.get(reverse('staff:disciplinary_actions'))
        self.assertEqual(web_list.status_code, 200)
        web_create = self.client.post(
            reverse('staff:create_disciplinary_action'), {
                'user': self.member_a.pk, 'action_type': 'WARNING',
                'reason': 'Flag off'})
        self.assertEqual(DisciplinaryAction.objects.count(), 1)


class DisciplineMigrationMappingTests(TransactionTestCase):
    """0022: is_approved=True -> APPROVED (decided_by=approved_by);
    every other record -> PENDING. Nothing is deleted."""

    migrate_from = [('staff', '0021_memberexportlog')]
    migrate_to = [('staff', '0022_disciplinaryaction_decided_at_and_more')]

    def setUp(self):
        super().setUp()
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        self.executor = MigrationExecutor(connection)
        self.executor.migrate(self.migrate_from)
        old_apps = self.executor.loader.project_state(self.migrate_from).apps
        OldUser = old_apps.get_model('staff', 'User')
        OldAction = old_apps.get_model('staff', 'DisciplinaryAction')
        subject = OldUser.objects.create(
            username='d2_mig_subject', phone='mig-subject', status='VERIFIED')
        decider = OldUser.objects.create(
            username='d2_mig_decider', phone='mig-decider', status='VERIFIED')
        OldAction.objects.create(
            user=subject, action_type='WARNING', reason='Was approved',
            issued_by=decider, approved_by=decider, is_approved=True)
        OldAction.objects.create(
            user=subject, action_type='SUSPENSION', reason='Was pending',
            issued_by=decider, is_approved=False)
        self.executor.loader.build_graph()
        self.executor.migrate(self.migrate_to)

    def tearDown(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        # §62: restore ALL leaf migrations, not just 0022 — leaving the
        # database at 0022 breaks later tests using newer User fields.
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_mapping(self):
        from django.apps import apps
        Action = apps.get_model('staff', 'DisciplinaryAction')
        approved = Action.objects.get(reason='Was approved')
        self.assertEqual(approved.status, 'APPROVED')
        # values() avoids loading the full current User model while the
        # database is at the 0022 state (newer columns do not exist yet).
        self.assertEqual(
            Action.objects.filter(pk=approved.pk)
            .values_list('decided_by__username', flat=True).first(),
            'd2_mig_decider')
        pending = Action.objects.get(reason='Was pending')
        self.assertEqual(pending.status, 'PENDING')
        self.assertEqual(Action.objects.count(), 2)
