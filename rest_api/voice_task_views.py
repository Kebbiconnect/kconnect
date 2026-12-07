"""Member Voice Task API (§40, owner 6 Dec 2026).

Endpoints for the Android app, enforcing exactly the website rules
via ``core.services.voice_tasks``: tasks are created only by the
Director of Media & Communications; a completed task is 1 point;
State executives earn no points but their record is kept; Highest
Engagers is Top 100 with a 5 point minimum; tier views are scoped
to the viewer's own area; the performance views are ICT Admin only.
"""
from django.shortcuts import get_object_or_404
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.ict_admin import is_ict_admin
from core.models import VoiceCompletion, VoiceTask
from core.services import voice_tasks as svc
from leadership.access import role_title
from staff.models import User
from .permissions import IsVerifiedMember

AUTH = [permissions.IsAuthenticated, IsVerifiedMember]


class VoiceTaskSerializer(serializers.ModelSerializer):
    completed = serializers.SerializerMethodField()
    actions = serializers.SerializerMethodField()

    class Meta:
        model = VoiceTask
        fields = ['id', 'title', 'post_url', 'actions', 'closes_at',
                  'created_at', 'completed']

    def get_actions(self, obj):
        labels = dict(VoiceTask.ACTION_CHOICES)
        return [{'key': a, 'label': labels[a]} for a in (obj.actions or [])
                if a in labels]

    def get_completed(self, obj):
        done = self.context.get('completed_ids')
        if done is None:
            user = self.context['request'].user
            done = set(VoiceCompletion.objects.filter(
                user=user, is_valid=True).values_list('task_id', flat=True))
            self.context['completed_ids'] = done
        return obj.pk in done


def _member_context(request):
    completed_ids = set(VoiceCompletion.objects.filter(
        user=request.user, is_valid=True).values_list('task_id', flat=True))
    return {'request': request, 'completed_ids': completed_ids}


class VoiceTaskListCreateView(APIView):
    """GET: every task with the member's own completion state.
    POST: create a task — Director of Media & Communications only."""
    permission_classes = AUTH

    def get(self, request):
        tasks = VoiceTask.objects.all()
        return Response(VoiceTaskSerializer(
            tasks, many=True, context=_member_context(request)).data)

    def post(self, request):
        if not svc.is_task_creator(request.user):
            return Response(
                {'detail': 'Only the Director of Media & Communications '
                           'can create a task.'},
                status=status.HTTP_403_FORBIDDEN)
        data = request.data
        task = VoiceTask(
            title=(data.get('title') or '').strip(),
            post_url=(data.get('post_url') or '').strip(),
            actions=data.get('actions') or [VoiceTask.ACTION_SHARE],
            closes_at=data.get('closes_at'),
            created_by=request.user)
        try:
            task.full_clean()
        except Exception as exc:
            return Response({'detail': getattr(exc, 'message_dict', str(exc))},
                            status=status.HTTP_400_BAD_REQUEST)
        task.save()
        svc.notify_task_created(task)
        return Response(VoiceTaskSerializer(
            task, context=_member_context(request)).data,
            status=status.HTTP_201_CREATED)


class VoiceTaskDetailView(APIView):
    permission_classes = AUTH

    def get(self, request, pk):
        task = get_object_or_404(VoiceTask, pk=pk)
        return Response(VoiceTaskSerializer(
            task, context=_member_context(request)).data)


class VoiceTaskCompleteView(APIView):
    """POST: the member's "I have done it" for one task."""
    permission_classes = AUTH

    def post(self, request, pk):
        task = get_object_or_404(VoiceTask, pk=pk)
        try:
            completion, _ = svc.complete_task(request.user, task)
        except svc.VoiceTaskError as exc:
            return Response({'detail': exc.message},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'task': task.pk, 'completed': completion.is_valid,
            'points': svc.points_for(request.user),
            'rank': svc.rank_for(request.user),
        })


class VoiceTaskMySummaryView(APIView):
    """GET: the member's own points and rank."""
    permission_classes = AUTH

    def get(self, request):
        return Response({
            'points': svc.points_for(request.user),
            'rank': svc.rank_for(request.user),
        })


class VoiceTaskEngagersView(APIView):
    """GET: Highest Engagers — Top 100, 5 completed tasks minimum."""
    permission_classes = AUTH

    def get(self, request):
        rows = [{
            'rank': row['rank'],
            'user_id': row['user'].pk,
            'name': row['user'].get_full_name() or row['user'].username,
            'points': row['points'],
        } for row in svc.top_engagers()]
        return Response(rows)


class VoiceTaskOverviewView(APIView):
    """GET: who did / did not do a task, scoped to the viewer's own
    area (Ward / LGA / Zonal), or everyone for the President and the
    Director of Monitoring & Compliance."""
    permission_classes = AUTH

    def get(self, request):
        if not svc.can_view_task_overview(request.user):
            return Response({'detail': 'Your role does not include the '
                                       'task overview.'},
                            status=status.HTTP_403_FORBIDDEN)
        task_id = request.query_params.get('task')
        task = (get_object_or_404(VoiceTask, pk=task_id) if task_id
                else VoiceTask.objects.first())
        if task is None:
            return Response({'task': None, 'members': []})
        members = svc.overview_members(request.user).select_related(
            'role_definition', 'lga', 'ward').order_by(
            'first_name', 'last_name', 'username')
        done_ids = set(VoiceCompletion.objects.filter(
            task=task, is_valid=True).values_list('user_id', flat=True))
        invalid_ids = set(VoiceCompletion.objects.filter(
            task=task, is_valid=False).values_list('user_id', flat=True))
        rows = [{
            'user_id': m.pk,
            'name': m.get_full_name() or m.username,
            'role': role_title(m) or '',
            'lga': m.lga.name if m.lga_id else '',
            'ward': m.ward.name if m.ward_id else '',
            'is_executive': svc.is_state_executive(m),
            'completed': m.pk in done_ids,
            'invalidated': m.pk in invalid_ids,
        } for m in members]
        return Response({
            'task': VoiceTaskSerializer(
                task, context=_member_context(request)).data,
            'members': rows,
        })


class VoiceTaskInvalidateView(APIView):
    """POST {user_id, valid}: a leader in whose scope the member sits
    marks a completion as not counting (or restores it)."""
    permission_classes = AUTH

    def post(self, request, pk):
        task = get_object_or_404(VoiceTask, pk=pk)
        try:
            member = User.objects.get(pk=request.data.get('user_id'))
        except (User.DoesNotExist, ValueError, TypeError):
            return Response({'detail': 'Member not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if not svc.can_manage_completion(request.user, member):
            return Response({'detail': 'That member is outside your area.'},
                            status=status.HTTP_403_FORBIDDEN)
        completion = get_object_or_404(
            VoiceCompletion, task=task, user=member)
        if request.data.get('valid', False):
            svc.restore_completion(request.user, completion)
        else:
            svc.invalidate_completion(request.user, completion)
        return Response({'task': task.pk, 'user_id': member.pk,
                         'completed': completion.is_valid})


class _IctOnly:
    def _forbidden(self, request):
        if not is_ict_admin(request.user):
            return Response({'detail': 'ICT Admin only.'},
                            status=status.HTTP_403_FORBIDDEN)
        return None


class VoiceTaskPerformanceLgasView(_IctOnly, APIView):
    permission_classes = AUTH

    def get(self, request):
        denied = self._forbidden(request)
        if denied:
            return denied
        return Response([{
            'lga_id': row['lga'].pk, 'lga': row['lga'].name,
            'zone': row['zone'].name if row['zone'] else '',
            'members': row['members'], 'given': row['given'],
            'completed': row['completed'], 'not_done': row['not_done'],
            'percent': row['percent'],
        } for row in svc.lga_performance()])


class VoiceTaskPerformanceMembersView(_IctOnly, APIView):
    permission_classes = AUTH

    def get(self, request):
        denied = self._forbidden(request)
        if denied:
            return denied
        rows = svc.member_performance(
            search=request.query_params.get('q', ''),
            lga_id=request.query_params.get('lga') or None)
        return Response([{
            'user_id': row['user'].pk,
            'name': row['user'].get_full_name() or row['user'].username,
            'role': role_title(row['user']) or '',
            'lga': row['user'].lga.name if row['user'].lga_id else '',
            'ward': row['user'].ward.name if row['user'].ward_id else '',
            'done': row['done'], 'missed': row['missed'],
            'points': row['points'], 'is_executive': row['is_executive'],
        } for row in rows])
