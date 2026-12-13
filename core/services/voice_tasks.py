"""Member Voice Task rules (§40, owner 6 Dec 2026).

Single home for the task system's business rules, shared by the
website pages and the REST API so both enforce exactly the same
rules:

- tasks are created only by the Director of Media & Communications;
- one completed task = 1 point, computed from valid completions only
  (a leader may invalidate a completion; the point then disappears);
- the 20 State executive roles earn no points and never appear on
  the Highest Engagers list, but their did / did-not record is kept;
- Highest Engagers = Top 100, minimum 5 points to appear, ties broken
  by who reached the points first;
- two reminders before a task closes (halfway, then the last day),
  only to members who have not completed the task.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from core.models import VoiceCompletion, VoiceTask, VoiceTaskReminder
from leadership.access import role_title, users_in_jurisdiction
from staff.models import User

MIN_POINTS_FOR_ENGAGERS = 5
ENGAGERS_LIMIT = 100
STATE_OVERSIGHT_TITLES = {'President', 'Director of Monitoring & Compliance'}


class VoiceTaskError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


def is_state_executive(user):
    """The 20 State executive roles (``role == 'STATE'``) are excluded
    from point recognition; Zonal, LGA and Ward role holders are not."""
    return getattr(user, 'role', None) == 'STATE'


def is_task_creator(user):
    """Only the Director of Media & Communications creates tasks
    (a superuser may also act, mirroring editorial.manager())."""
    if not getattr(user, 'is_authenticated', False) or not user.is_active:
        return False
    if user.is_superuser:
        return True
    return (user.status == 'VERIFIED'
            and role_title(user) == 'Director of Media & Communications')


def valid_completions(user):
    return VoiceCompletion.objects.filter(user=user, is_valid=True)


def points_for(user):
    """Points are valid completions only; executives always score 0."""
    if user is None or is_state_executive(user):
        return 0
    return valid_completions(user).count()


def _ranked_point_earners():
    """All non-executive verified members with at least 1 point,
    ordered for the Highest Engagers list: points descending, then
    whoever reached that points total first (the completion time of
    the completion that brought them to the total) ranks higher."""
    counts = (VoiceCompletion.objects
              .filter(is_valid=True)
              .exclude(user__role='STATE')
              .filter(user__status='VERIFIED', user__is_superuser=False)
              .values('user_id')
              .annotate(points=Count('id')))
    points_by_user = {row['user_id']: row['points'] for row in counts}
    if not points_by_user:
        return []
    reached_at = {}
    completions = (VoiceCompletion.objects
                   .filter(is_valid=True, user_id__in=points_by_user.keys())
                   .order_by('user_id', 'completed_at', 'pk')
                   .values('user_id', 'completed_at'))
    seen = {}
    for row in completions:
        seen[row['user_id']] = seen.get(row['user_id'], 0) + 1
        if seen[row['user_id']] == points_by_user[row['user_id']]:
            reached_at[row['user_id']] = row['completed_at']
    users = {u.pk: u for u in User.objects.filter(pk__in=points_by_user.keys())}
    ranked = [
        {'user': users[uid], 'points': pts, 'reached_at': reached_at.get(uid)}
        for uid, pts in points_by_user.items() if uid in users
    ]
    ranked.sort(key=lambda r: (-r['points'], r['reached_at'] or timezone.now(), r['user'].pk))
    for index, row in enumerate(ranked, start=1):
        row['rank'] = index
    return ranked


def top_engagers(limit=ENGAGERS_LIMIT):
    """Highest Engagers: at most ``limit`` members, and only members
    who have reached the 5 completed tasks minimum."""
    return [row for row in _ranked_point_earners()
            if row['points'] >= MIN_POINTS_FOR_ENGAGERS][:limit]


def rank_for(user):
    """The member's rank among all point earners, or None when the
    member has no points (executives always None: they earn none)."""
    if user is None or is_state_executive(user):
        return None
    for row in _ranked_point_earners():
        if row['user'].pk == user.pk:
            return row['rank']
    return None


@transaction.atomic
def complete_task(user, task):
    """Record the member's "I have done it" for a task. Idempotent:
    confirming again returns the existing completion. An invalidated
    completion is not revived by re-confirming."""
    if not task.is_open:
        raise VoiceTaskError('task_closed', 'This task has closed.')
    completion, created = VoiceCompletion.objects.get_or_create(
        task=task, user=user)
    return completion, created


@transaction.atomic
def invalidate_completion(actor, completion):
    """A leader marks a completion as not counting (spam / copy-paste
    work). The row is kept; the point disappears because points are
    computed from valid completions only."""
    if completion.is_valid:
        completion.is_valid = False
        completion.invalidated_by = actor
        completion.invalidated_at = timezone.now()
        completion.save(update_fields=['is_valid', 'invalidated_by', 'invalidated_at'])
    return completion


@transaction.atomic
def restore_completion(actor, completion):
    if not completion.is_valid:
        completion.is_valid = True
        completion.invalidated_by = None
        completion.invalidated_at = None
        completion.save(update_fields=['is_valid', 'invalidated_by', 'invalidated_at'])
    return completion


def can_view_task_overview(user):
    """Tier task views: Ward / LGA / Zonal role holders see their own
    area; the President and the Director of Monitoring & Compliance
    see everyone, including the executives' record."""
    if not getattr(user, 'is_authenticated', False) or not user.is_active:
        return False
    if user.is_superuser:
        return True
    if user.status != 'VERIFIED':
        return False
    return (user.role in {'WARD', 'LGA', 'ZONAL'}
            or role_title(user) in STATE_OVERSIGHT_TITLES)


def overview_members(user):
    """Verified members inside the viewer's task-overview scope."""
    base = User.objects.filter(status='VERIFIED', is_superuser=False)
    if user.is_superuser or role_title(user) in STATE_OVERSIGHT_TITLES:
        return base
    return users_in_jurisdiction(user, base)


def can_manage_completion(actor, member):
    """Invalidation follows the same scope as the task overview."""
    if not can_view_task_overview(actor):
        return False
    return overview_members(actor).filter(pk=member.pk).exists()


def lga_performance():
    """ICT Admin per-LGA view: every LGA, its zone, and for all tasks
    so far — tasks given (members x tasks), completed, not done, %."""
    from leadership.models import LGA
    total_tasks = VoiceTask.objects.count()
    rows = []
    lgas = LGA.objects.select_related('zone').order_by('zone__name', 'name')
    for lga in lgas:
        members = User.objects.filter(
            status='VERIFIED', is_superuser=False, lga=lga)
        member_count = members.count()
        given = member_count * total_tasks
        completed = VoiceCompletion.objects.filter(
            is_valid=True, user__in=members).count()
        rows.append({
            'lga': lga, 'zone': lga.zone, 'members': member_count,
            'given': given, 'completed': completed,
            'not_done': given - completed,
            'percent': round(completed * 100 / given, 1) if given else 0,
        })
    return rows


def member_performance(search='', lga_id=None):
    """ICT Admin per-member view: every verified member's task record
    — done, missed, points. Executives are included (their record is
    monitored) with points shown as None: they earn none."""
    total_tasks = VoiceTask.objects.count()
    members = (User.objects.filter(status='VERIFIED', is_superuser=False)
               .select_related('role_definition', 'lga', 'ward', 'zone')
               .order_by('first_name', 'last_name', 'username'))
    if search:
        from django.db.models import Q
        members = members.filter(
            Q(first_name__icontains=search) | Q(last_name__icontains=search)
            | Q(username__icontains=search))
    if lga_id:
        members = members.filter(lga_id=lga_id)
    done_counts = dict(VoiceCompletion.objects.filter(
        is_valid=True).values_list('user_id').annotate(n=Count('id')))
    rows = []
    for member in members:
        done = done_counts.get(member.pk, 0)
        executive = is_state_executive(member)
        rows.append({
            'user': member, 'done': done, 'missed': total_tasks - done,
            'points': None if executive else done,
            'is_executive': executive,
        })
    return rows


def notify_task_created(task):
    """Every verified member is notified that a new task is available
    (event TASK_AVAILABLE — on the notification allow-list)."""
    from core.notifications import notify_all_members
    return notify_all_members(
        'TASK_AVAILABLE', 'New task', task.title,
        link='/account/voice-tasks/', target_type='voice_task',
        target_id=task.pk, exclude_user_id=task.created_by_id)


def _reminder_stage_due(task, now):
    """Which reminder stages are due for a task at ``now``: stage 1 at
    the halfway point of the task window, stage 2 on the last day
    (the final 24 hours before closing). A closed task is due none."""
    if now >= task.closes_at:
        return []
    midpoint = task.created_at + (task.closes_at - task.created_at) / 2
    due = []
    if now >= midpoint:
        due.append(VoiceTaskReminder.STAGE_HALFWAY)
    if now >= task.closes_at - timedelta(days=1):
        due.append(VoiceTaskReminder.STAGE_LAST_DAY)
    return due


def send_due_reminders(now=None):
    """Send every due task reminder and record what was sent.

    Idempotent and safe to run at any cadence: a (task, member, stage)
    row in VoiceTaskReminder proves the reminder already went out, and
    members who have completed the task (a valid completion) are
    skipped. Returns a summary dict for the management command.
    """
    from core.notifications import notify
    now = now or timezone.now()
    summary = {'tasks': 0, 'sent': 0}
    open_tasks = list(VoiceTask.objects.filter(
        closes_at__gt=now).order_by('created_at'))
    # §63: this command runs on every 30-minute intelligence tick.
    # Decide what is due BEFORE loading members, and load only member
    # ids — the loop uses nothing but the pk. Previously every tick
    # read every verified member as a full row from Neon even when no
    # task was open or no reminder stage was due.
    due_tasks = [(task, _reminder_stage_due(task, now)) for task in open_tasks]
    due_tasks = [(task, stages) for task, stages in due_tasks if stages]
    if not due_tasks:
        return summary
    members = list(User.objects.filter(
        status='VERIFIED', is_active=True, is_superuser=False).only('id'))
    for task, due_stages in due_tasks:
        summary['tasks'] += 1
        completed_ids = set(VoiceCompletion.objects.filter(
            task=task, is_valid=True).values_list('user_id', flat=True))
        sent_ids = set(VoiceTaskReminder.objects.filter(
            task=task).values_list('user_id', 'stage'))
        for stage in due_stages:
            for member in members:
                if member.pk in completed_ids or (member.pk, stage) in sent_ids:
                    continue
                with transaction.atomic():
                    _, created = VoiceTaskReminder.objects.get_or_create(
                        task=task, user=member, stage=stage)
                    if not created:
                        continue
                    notify(member, notif_type='INFO', title='Task reminder',
                           message=task.title, link='/account/voice-tasks/',
                           event='TASK_REMINDER', target_type='voice_task',
                           target_id=task.pk)
                    summary['sent'] += 1
    return summary
