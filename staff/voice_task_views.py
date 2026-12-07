"""Member Voice Task pages (§40, owner 6 Dec 2026).

Kept out of the (very large) staff/views.py: the member's own task
list, the completion POST, and the tier task overview with its
invalidate/restore and report actions. Every rule comes from
core.services.voice_tasks — these views only render and route.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Report, VoiceCompletion, VoiceTask
from core.services import voice_tasks as svc
from core.services.reports import ReportWorkflowError, create_report
from leadership.access import is_verified, role_title

REPORT_ROLES = {'WARD', 'LGA', 'ZONAL'}


def _require_verified(request):
    """Verified members only; anyone else is sent to the dashboard
    with a message, following the staff app's own pattern."""
    if is_verified(request.user):
        return None
    messages.warning(request, 'Your account is pending verification.')
    return redirect('staff:dashboard')


@login_required
def voice_tasks(request):
    blocked = _require_verified(request)
    if blocked:
        return blocked
    now = timezone.now()
    completions = {
        c.task_id: c
        for c in VoiceCompletion.objects.filter(user=request.user)
    }
    tasks = list(VoiceTask.objects.all())
    # Open tasks first (soonest closing first), then closed, newest first.
    tasks.sort(key=lambda t: (0, t.closes_at.timestamp())
               if t.closes_at > now else (1, -t.created_at.timestamp()))
    rows = []
    for task in tasks:
        completion = completions.get(task.pk)
        if completion is not None and completion.is_valid:
            state = 'completed'
        elif completion is not None:
            state = 'invalidated'
        elif task.closes_at > now:
            state = 'open'
        else:
            state = 'closed'
        rows.append({'task': task, 'completion': completion, 'state': state})
    return render(request, 'staff/voice_tasks.html', {
        'rows': rows,
        'points': svc.points_for(request.user),
        'rank': svc.rank_for(request.user),
        'engagers': svc.top_engagers(),
    })


@login_required
@require_POST
def voice_task_complete(request, pk):
    blocked = _require_verified(request)
    if blocked:
        return blocked
    task = get_object_or_404(VoiceTask, pk=pk)
    try:
        svc.complete_task(request.user, task)
    except svc.VoiceTaskError as exc:
        messages.error(request, exc.message)
    else:
        messages.success(request, 'Task completed.')
    return redirect('staff:voice_tasks')


def _overview_context(request, selected):
    members = list(
        svc.overview_members(request.user)
        .select_related('role_definition', 'lga', 'ward')
        .order_by('first_name', 'last_name', 'username'))
    completions = {}
    if selected is not None:
        completions = {
            c.user_id: c
            for c in VoiceCompletion.objects.filter(task=selected)
        }
    rows = []
    for member in members:
        completion = completions.get(member.pk)
        if completion is not None and completion.is_valid:
            state = 'Completed'
        elif completion is not None:
            state = 'Invalidated'
        else:
            state = 'Not completed'
        rows.append({
            'member': member,
            'title': role_title(member),
            'completion': completion,
            'state': state,
            'is_executive': svc.is_state_executive(member),
            'can_manage': bool(completion) and svc.can_manage_completion(
                request.user, member),
        })
    return rows


@login_required
def voice_task_overview(request):
    blocked = _require_verified(request)
    if blocked:
        return blocked
    if not svc.can_view_task_overview(request.user):
        raise PermissionDenied
    tasks = list(VoiceTask.objects.all())
    selected = None
    wanted = request.GET.get('task', '')
    if wanted.isdigit():
        selected = next((t for t in tasks if t.pk == int(wanted)), None)
    if selected is None and tasks:
        selected = tasks[0]
    rows = _overview_context(request, selected)
    show_report = bool(
        selected is not None and not selected.is_open
        and request.user.role in REPORT_ROLES)
    return render(request, 'staff/voice_task_overview.html', {
        'tasks': tasks,
        'selected': selected,
        'rows': rows,
        'show_report': show_report,
    })


@login_required
@require_POST
def voice_task_invalidate(request, pk):
    blocked = _require_verified(request)
    if blocked:
        return blocked
    completion = get_object_or_404(VoiceCompletion, pk=pk)
    if not svc.can_manage_completion(request.user, completion.user):
        raise PermissionDenied
    if completion.is_valid:
        svc.invalidate_completion(request.user, completion)
        messages.success(request, 'Completion invalidated.')
    else:
        svc.restore_completion(request.user, completion)
        messages.success(request, 'Completion restored.')
    return redirect(
        f"{reverse('staff:voice_task_overview')}?task={completion.task_id}")


@login_required
@require_POST
def voice_task_report(request, pk):
    blocked = _require_verified(request)
    if blocked:
        return blocked
    if not svc.can_view_task_overview(request.user):
        raise PermissionDenied
    task = get_object_or_404(VoiceTask, pk=pk)
    back = redirect(
        f"{reverse('staff:voice_task_overview')}?task={task.pk}")
    if task.is_open or request.user.role not in REPORT_ROLES:
        messages.error(request, 'This task cannot be reported yet.')
        return back
    title = f'Voice Task Report: {task.title}'
    if Report.objects.filter(
            submitted_by=request.user, title=title).exists():
        messages.warning(request, 'This task report has already been sent.')
        return back
    members = list(svc.overview_members(request.user))
    completed_ids = set(VoiceCompletion.objects.filter(
        task=task, is_valid=True,
        user_id__in=[m.pk for m in members]).values_list('user_id', flat=True))
    done = [m for m in members if m.pk in completed_ids]
    not_done = [m for m in members if m.pk not in completed_ids]
    total = len(members)
    percent = round(len(done) * 100 / total) if total else 0
    lines = [
        f'Task: {task.title}',
        f'Members: {total}',
        f'Completed: {len(done)}',
        f'Not completed: {len(not_done)}',
        f'Completion: {percent}%',
        'Not completed:',
    ]
    if not_done:
        lines += [m.get_full_name() or m.username for m in not_done]
    else:
        lines.append('None')
    try:
        create_report(
            request.user, title=title, content='\n'.join(lines),
            period=f'Voice task: {task.title}')
    except ReportWorkflowError as exc:
        messages.error(request, exc.message)
    else:
        messages.success(request, 'Task report sent.')
    return back
