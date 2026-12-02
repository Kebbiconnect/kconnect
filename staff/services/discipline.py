"""§32 W-02 / Decision 2: the one shared discipline service.

Both the staff web views and the REST API discipline views delegate
here, so the website and the app enforce exactly the same rules:

- Proposal: a verified leader, only about someone in a lower tier
  inside the proposer's area. For a State officer, only the President
  or Vice President may propose. Never about oneself, a website
  administrator (superuser) or the President. A same-tier or upward
  target creates NO case; the proposer is told a confidential
  complaint may be sent to the Director of Legal Affairs & Ethics —
  no contact has been supplied, so the message names the office only
  and states the confidential online route is not yet available.
- Decision: the President. If the President proposed the case, the
  Vice President or website administration (a superuser account)
  decides. If the subject is the Vice President and the President
  proposed the case, the case is ON HOLD and every decision attempt
  is refused. The proposer and the subject can never decide. Warnings
  need the same decision as every other action. A case is decided
  once. Member status changes are applied only on approval, in the
  same transaction; rejection keeps the record with the reason, the
  decision maker and the time. The subject is notified of the outcome
  and reason after a decision.
- Legal advice: the Director of Legal Affairs & Ethics may record
  advice unless they are the proposer or the subject; it never
  substitutes for a decision. (As before, approval of a DISMISSAL
  additionally requires a favourable legal opinion on record.)
- Visibility: the President, Vice President and Director of Legal
  Affairs & Ethics see all cases except cases about themselves;
  everyone else sees only cases they opened.

Feature flag: settings.KPN_DISCIPLINE_ENABLED (default enabled — see
the constitution check recorded beside the setting). When off, case
creation and decisions are refused with a "discipline is not open"
message, while visibility/lists keep working under these same rules.
The old unsafe flow (auto-approved warnings, state-tier self-approval,
delete-on-reject) exists in no flag state.
"""
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from leadership.access import is_in_jurisdiction, is_verified, role_title
from staff.models import DisciplinaryAction, User
from staff.services.member_admin import TIER_RANK

GUIDANCE_MESSAGE = (
    'No disciplinary case can be opened against this member. '
    'A confidential complaint may be sent to the Director of Legal '
    'Affairs & Ethics. The confidential online route is not yet '
    'available.')
CLOSED_MESSAGE = (
    'Discipline is not open: new disciplinary cases and decisions are '
    'currently switched off.')
ON_HOLD_MESSAGE = (
    'This case is on hold: the subject is the Vice President and the '
    'case was proposed by the President, so no one may decide it.')
LEGAL_TITLE = 'Director of Legal Affairs & Ethics'
SEE_ALL_TITLES = {'President', 'Vice President', LEGAL_TITLE}
PERMISSION_CODES = {
    'permission_denied', 'not_decider', 'proposer_cannot_decide',
    'subject_cannot_decide',
}


class DisciplineError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass
class ProposeCheck:
    allowed: bool
    code: str = ''
    message: str = ''


def discipline_enabled():
    return bool(getattr(settings, 'KPN_DISCIPLINE_ENABLED', True))


def tier_of(user):
    role_definition = getattr(user, 'role_definition', None)
    if role_definition is not None and getattr(role_definition, 'tier', None):
        return role_definition.tier
    return getattr(user, 'role', 'GENERAL')


def is_verified_leader(user):
    return bool(
        is_verified(user)
        and (tier_of(user) in {'STATE', 'ZONAL', 'LGA', 'WARD'}
             or getattr(user, 'role', None) in {'STATE', 'ZONAL', 'LGA', 'WARD'}))


def can_propose(proposer, subject):
    """Decision 2 proposal check. Returns a ProposeCheck; a same-tier
    or upward target is not an error of conduct but yields the
    confidential-complaint guidance with code 'confidential_complaint'
    and creates no case."""
    if not is_verified_leader(proposer):
        return ProposeCheck(False, 'permission_denied',
                            'Only a verified leader may open a disciplinary case.')
    if subject is None or getattr(subject, 'pk', None) is None:
        return ProposeCheck(False, 'invalid_subject', 'Select a member.')
    if subject.pk == proposer.pk:
        return ProposeCheck(False, 'self_case',
                            'You cannot open a disciplinary case about yourself.')
    if getattr(subject, 'is_superuser', False):
        return ProposeCheck(False, 'administrator_subject',
                            'Cannot create disciplinary actions against website administrators.')
    if role_title(subject) == 'President':
        return ProposeCheck(False, 'president_subject',
                            'Cannot create disciplinary actions against the '
                            'President. A complaint about the President is '
                            'handled outside the platform.')
    subject_tier = tier_of(subject)
    if subject_tier == 'STATE':
        if role_title(proposer) not in {'President', 'Vice President'}:
            return ProposeCheck(False, 'confidential_complaint', GUIDANCE_MESSAGE)
        return ProposeCheck(True)
    if TIER_RANK.get(tier_of(proposer), -1) <= TIER_RANK.get(subject_tier, 99):
        return ProposeCheck(False, 'confidential_complaint', GUIDANCE_MESSAGE)
    if not is_in_jurisdiction(proposer, subject):
        return ProposeCheck(False, 'outside_jurisdiction',
                            'This member is outside your area.')
    return ProposeCheck(True)


def proposable_subjects(proposer):
    """Queryset of members ``proposer`` may open a case about — used to
    limit the web form's target choices to service-approved subjects."""
    candidates = User.objects.filter(
        status='VERIFIED', is_superuser=False).exclude(pk=proposer.pk)
    allowed = [user.pk for user in candidates if can_propose(proposer, user).allowed]
    return User.objects.filter(pk__in=allowed).order_by('last_name', 'first_name')


def propose_case(proposer, subject, action_type, reason):
    if not discipline_enabled():
        raise DisciplineError('discipline_closed', CLOSED_MESSAGE)
    if action_type not in dict(DisciplinaryAction.ACTION_CHOICES):
        raise DisciplineError('invalid_action', 'Select a valid action type.')
    reason = str(reason or '').strip()
    if not reason:
        raise DisciplineError('invalid_reason', 'A reason is required.')
    check = can_propose(proposer, subject)
    if not check.allowed:
        raise DisciplineError(check.code, check.message)
    return DisciplinaryAction.objects.create(
        user=subject, action_type=action_type, reason=reason,
        issued_by=proposer, status='PENDING', is_approved=False)


def case_on_hold(case):
    return (role_title(case.user) == 'Vice President'
            and case.issued_by_id
            and role_title(case.issued_by) == 'President')


def can_decide(decider, case):
    if case.status != 'PENDING':
        return ProposeCheck(False, 'already_decided',
                            'This case has already been decided.')
    if case_on_hold(case):
        return ProposeCheck(False, 'on_hold', ON_HOLD_MESSAGE)
    if decider is None or getattr(decider, 'pk', None) is None:
        return ProposeCheck(False, 'permission_denied',
                            'You do not have permission to decide disciplinary cases.')
    if case.issued_by_id and decider.pk == case.issued_by_id:
        return ProposeCheck(False, 'proposer_cannot_decide',
                            'The proposer of a case can never decide it.')
    if decider.pk == case.user_id:
        return ProposeCheck(False, 'subject_cannot_decide',
                            'The subject of a case can never decide it.')
    proposer_is_president = bool(
        case.issued_by_id and role_title(case.issued_by) == 'President')
    if proposer_is_president:
        # The Vice President or website administration decides.
        if getattr(decider, 'is_superuser', False) and decider.is_active:
            return ProposeCheck(True)
        if role_title(decider) == 'Vice President' and is_verified(decider):
            return ProposeCheck(True)
        return ProposeCheck(False, 'not_decider',
                            'Because the President proposed this case, only the '
                            'Vice President or website administration may decide it.')
    if role_title(decider) == 'President' and is_verified(decider):
        return ProposeCheck(True)
    return ProposeCheck(False, 'not_decider',
                        'Only the President may decide disciplinary cases.')


def decide_case(decider, case, decision, reason=''):
    """Apply a Decision 2 decision atomically. ``decision`` accepts
    approve/reject (any case, with or without a trailing 'd')."""
    if not discipline_enabled():
        raise DisciplineError('discipline_closed', CLOSED_MESSAGE)
    normalized = {'APPROVE': 'APPROVE', 'APPROVED': 'APPROVE',
                  'REJECT': 'REJECT', 'REJECTED': 'REJECT'}.get(
                      str(decision or '').strip().upper())
    if normalized not in {'APPROVE', 'REJECT'}:
        raise DisciplineError('invalid_decision', 'Decision must be approve or reject.')
    reason = str(reason or '').strip()
    with transaction.atomic():
        locked = (DisciplinaryAction.objects.select_for_update()
                  .select_related('user', 'issued_by').get(pk=case.pk))
        check = can_decide(decider, locked)
        if not check.allowed:
            raise DisciplineError(check.code, check.message)
        if (normalized == 'APPROVE' and locked.action_type == 'DISMISSAL'
                and (not locked.legal_reviewed_by_id or not locked.legal_approved)):
            raise DisciplineError(
                'legal_required',
                'A favorable legal opinion is required before dismissal approval.')
        locked.status = 'APPROVED' if normalized == 'APPROVE' else 'REJECTED'
        locked.decided_by = decider
        locked.decided_at = timezone.now()
        locked.decision_reason = reason
        locked.approved_by = decider if normalized == 'APPROVE' else None
        locked.save(update_fields=[
            'status', 'decided_by', 'decided_at', 'decision_reason',
            'approved_by', 'is_approved'])
        if normalized == 'APPROVE':
            member = locked.user
            if locked.action_type == 'SUSPENSION':
                member.status = 'SUSPENDED'
                member.save(update_fields=['status', 'updated_at'])
            elif locked.action_type == 'DISMISSAL':
                # §31: dismissal is terminal (DISMISSED + inactive).
                member.status = 'DISMISSED'
                member.is_active = False
                member.save(update_fields=['status', 'is_active', 'updated_at'])
        from core.notifications import notify
        outcome = locked.get_status_display()
        message = (f'A disciplinary case about you has been decided: '
                   f'{locked.get_action_type_display()} — {outcome}.')
        if reason:
            message += f' Reason: {reason}'
        notify(locked.user, notif_type='ACTION',
               title='Disciplinary Decision', message=message,
               event='DISCIPLINE_DECIDED', target_type='disciplinary_action',
               target_id=locked.pk)
        return locked


def can_record_legal_advice(adviser, case):
    if role_title(adviser) != LEGAL_TITLE or not is_verified(adviser):
        return ProposeCheck(False, 'permission_denied',
                            'Only the Director of Legal Affairs & Ethics may '
                            'record legal advice.')
    if case.issued_by_id and adviser.pk == case.issued_by_id:
        return ProposeCheck(False, 'proposer_cannot_advise',
                            'The proposer of a case cannot record legal advice on it.')
    if adviser.pk == case.user_id:
        return ProposeCheck(False, 'subject_cannot_advise',
                            'The subject of a case cannot record legal advice on it.')
    if case.status != 'PENDING':
        return ProposeCheck(False, 'already_decided',
                            'This case has already been decided.')
    return ProposeCheck(True)


def record_legal_advice(adviser, case, opinion, approved):
    check = can_record_legal_advice(adviser, case)
    if not check.allowed:
        raise DisciplineError(check.code, check.message)
    opinion = str(opinion or '').strip()
    if not opinion:
        raise DisciplineError('invalid_opinion', 'This field is required.')
    case.legal_opinion = opinion
    case.legal_approved = bool(approved)
    case.legal_reviewed_by = adviser
    case.legal_reviewed_at = timezone.now()
    case.save(update_fields=[
        'legal_opinion', 'legal_approved', 'legal_reviewed_by',
        'legal_reviewed_at'])
    return case


def visible_cases(user, queryset=None):
    """Decision 2 visibility: President, Vice President and the Legal
    Director see all cases except cases about themselves; everyone
    else sees only cases they opened."""
    base = queryset if queryset is not None else DisciplinaryAction.objects.all()
    base = base.filter(user__is_superuser=False).select_related(
        'user', 'issued_by', 'decided_by').order_by('-created_at')
    if getattr(user, 'pk', None) is None:
        return base.none()
    if role_title(user) in SEE_ALL_TITLES and is_verified(user):
        return base.exclude(user=user)
    return base.filter(issued_by=user)
