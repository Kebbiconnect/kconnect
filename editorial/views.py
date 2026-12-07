from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import Count
from .access import active, editor, manager, items_for
from leadership.capabilities import capabilities_for


def _cap(user, capability):
    """§41: does this user hold an existing tracker capability?"""
    return bool(user is not None and user.is_authenticated
                and (user.is_superuser or capability in capabilities_for(user)))
from .forms import DraftForm, SourceForm, VoicePostForm, VoiceTaskForm
from .models import Audit, Control, Item, Job, LinkCheck, Source
from .services import act, save_review, source_current

def errors(request,exc):
    for text in exc.messages:messages.error(request,text)

@login_required
def index(request):
    if not active(request.user):raise PermissionDenied
    rows=items_for(request.user)
    kind=request.GET.get('kind','');state=request.GET.get('state','')
    if kind in dict(Item.KIND):rows=rows.filter(kind=kind)
    if state in dict(Item.STATE):rows=rows.filter(state=state)
    if request.GET.get('report','').isdigit():rows=rows.filter(report_id=int(request.GET['report']))
    # Consistency Rounds C+D — desk charts, aggregated over exactly the
    # items this user may see (items_for scope is unchanged).
    from datetime import timedelta
    from django.utils import timezone as _tz
    from core.dashboard_charts import bar_rows, count_by
    _scoped = items_for(request.user)
    # §33 verification fix (2 Dec 2026): localdate(), not now().date() —
    # the __date lookups below resolve in TIME_ZONE (Africa/Lagos)
    # while now().date() is the UTC date, so for the first hour after
    # Lagos midnight the day bars silently missed "today".
    _today = _tz.localdate()
    _day_counts = {}
    for _row in _scoped.filter(created_at__date__gte=_today - timedelta(days=13)).values('created_at__date').annotate(n=Count('id')):
        _day_counts[_row['created_at__date']] = _row['n']
    chart_state_bars = bar_rows(count_by(_scoped, 'state', Item.STATE))
    chart_day_bars = bar_rows([
        ((_today - timedelta(days=_i)).strftime('%d %b'),
         _day_counts.get(_today - timedelta(days=_i), 0))
        for _i in range(13, -1, -1)
    ])
    page=Paginator(rows,25).get_page(request.GET.get('page'))
    control,_=Control.objects.get_or_create(pk=1)
    jobs=Job.objects.filter(item__in=items_for(request.user)).exclude(state='DONE').select_related('item')[:20]
    if manager(request.user):jobs=Job.objects.exclude(state='DONE').select_related('item','source')[:30]
    return render(request,'editorial/index.html',{'page':page,'kinds':Item.KIND,'states':Item.STATE,'kind':kind,'state':state,'control':control,'feature_enabled':settings.KPN_EDITORIAL_ENABLED,'can_manage':manager(request.user),'can_edit':editor(request.user),'jobs':jobs,'brain_waiting':Item.objects.filter(state='WAITING').count(),'brain_queued':Job.objects.filter(kind='GENERATE',state='QUEUED').count(),'sources':Source.objects.all() if manager(request.user) else [],'links':LinkCheck.objects.select_related('opportunity').order_by('-day','pk')[:20] if editor(request.user) else [],'chart_state_bars':chart_state_bars,'chart_day_bars':chart_day_bars,
    # §41: tracker entry points (existing capabilities only — no new role powers).
    'can_manage_promises': _cap(request.user, 'MANAGE_PROMISES'),
    'can_manage_projects': _cap(request.user, 'MANAGE_PROJECTS')})

@login_required
def detail(request,pk):
    item=get_object_or_404(items_for(request.user),pk=pk)
    form=DraftForm(request.POST or None,item=item)
    if request.method=='POST' and form.is_valid():
        data=dict(form.cleaned_data);version=data.pop('version')
        try:save_review(request.user,pk,data,version)
        except ValidationError as exc:errors(request,exc)
        else:messages.success(request,'Private draft saved. Nothing was published.');return redirect('editorial:detail',pk=pk)
    from leadership.capabilities import capabilities_for
    return render(request,'editorial/detail.html',{'can_publish_opportunity':request.user.is_superuser or 'MANAGE_HUBS' in capabilities_for(request.user),'item':item,'form':form,'current':source_current(item),'audit':item.audit.select_related('actor')[:30]})

@login_required
@require_POST
def action(request,pk):
    get_object_or_404(items_for(request.user),pk=pk)
    try:
        version=int(request.POST.get('version','0'))
        item=act(request.user,pk,request.POST.get('action',''),version,request.POST.get('confirmed')=='yes')
    except ValueError:messages.error(request,'Invalid item version.')
    except ValidationError as exc:errors(request,exc)
    else:
        messages.success(request,'Action completed by your account. Existing approval rules remain in place.')
    return redirect('editorial:detail',pk=pk)

@login_required
@require_POST
def control(request):
    if not manager(request.user):raise PermissionDenied
    with transaction.atomic():
        Control.objects.get_or_create(pk=1)
        row=Control.objects.select_for_update().get(pk=1)
        row.enabled=request.POST.get('enabled')=='yes';row.save()
        Audit.objects.create(actor=request.user,action='RESUMED' if row.enabled else 'PAUSED')
    messages.success(request,'Automation resumed.' if row.enabled else 'Automation paused.')
    return redirect('editorial:index')

@login_required
def source_edit(request,pk=None):
    if not manager(request.user):raise PermissionDenied
    source=get_object_or_404(Source,pk=pk) if pk else Source()
    form=SourceForm(request.POST or None,instance=source)
    if request.method=='POST' and form.is_valid():
        source=form.save();Audit.objects.create(actor=request.user,action='SOURCE_SAVED',detail={'source_id':source.pk})
        messages.success(request,'Source saved. Pages are fetched only by the bounded job runner.');return redirect('editorial:index')
    return render(request,'editorial/source.html',{'form':form,'source':source})

# ─── Community Voice management (§31, owner 1 Dec 2026) ─────────────────
# Creating a voice post by hand, editing a quote and regenerating its
# card used to be possible only through the Django admin, and no
# website navigation led to any of it. These pages live in the
# Editorial Assistant, behind the same editor() gate as the desk
# handoff actions, and publish exactly the way the brain path does
# (editorial/publish.py): a PUBLISHED CommunityVoicePost with a
# rendered quote card, and a member notification on create.

@login_required
def voice_list(request):
    if not editor(request.user):raise PermissionDenied
    from core.models import CommunityVoicePost
    posts=CommunityVoicePost.objects.select_related('lga','created_by')
    page=Paginator(posts,25).get_page(request.GET.get('page'))
    return render(request,'editorial/voices.html',{'page':page})

@login_required
def voice_new(request):
    if not editor(request.user):raise PermissionDenied
    form=VoicePostForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        from django.utils import timezone
        from core.voice_cards import render_card
        post=form.save(commit=False)
        # Match the brain publish path: a crafted summary quote,
        # published immediately with its quote card.
        post.format='QUOTE';post.is_summary=True
        post.status='PUBLISHED';post.published_at=timezone.now()
        post.created_by=request.user;post.reviewed_by=request.user
        post.save()
        post.card_image.save(f'voice-post-{post.pk}.png',render_card(post),save=True)
        Audit.objects.create(actor=request.user,action='VOICE_CREATED',detail={'voice_id':post.pk})
        # Published content notifies all members (§31 Fix 1), on any path.
        from core.notifications import notify_all_members
        transaction.on_commit(lambda pid=post.pk, title=post.title: notify_all_members(
            'NEW_VOICE', 'New Community Voice on KPN', title,
            link='/civic/community-voice/', target_type='voice', target_id=pid))
        messages.success(request,'Community Voice post published with its quote card.')
        return redirect('editorial:voice_edit',pk=post.pk)
    return render(request,'editorial/voice_form.html',{'form':form,'post':None})

@login_required
def voice_edit(request,pk):
    if not editor(request.user):raise PermissionDenied
    from core.models import CommunityVoicePost
    post=get_object_or_404(CommunityVoicePost,pk=pk)
    form=VoicePostForm(request.POST or None,instance=post)
    if request.method=='POST' and form.is_valid():
        form.save()
        Audit.objects.create(actor=request.user,action='VOICE_EDITED',detail={'voice_id':post.pk})
        messages.success(request,'Voice post saved. If the quote or attribution changed, regenerate the card so the image matches.')
        return redirect('editorial:voice_edit',pk=post.pk)
    return render(request,'editorial/voice_form.html',{'form':form,'post':post})

@login_required
@require_POST
def voice_regenerate(request,pk):
    if not editor(request.user):raise PermissionDenied
    from core.models import CommunityVoicePost
    from core.voice_cards import render_card
    post=get_object_or_404(CommunityVoicePost,pk=pk)
    # The website-UI equivalent of the §30 admin action: re-render
    # from the post's current fields and replace the card image.
    post.card_image.save(f'voice-post-{post.pk}.png',render_card(post),save=True)
    Audit.objects.create(actor=request.user,action='VOICE_CARD_REGENERATED',detail={'voice_id':post.pk})
    messages.success(request,'Quote card regenerated from the current quote and attribution.')
    return redirect('editorial:voice_edit',pk=post.pk)

# ─── Member Voice Tasks (§40, owner 6 Dec 2026) ───────────────────────
# Tasks are created by hand, by the Director of Media & Communications
# only (manager() gate), from a post already published on the KPN
# Facebook Page. Creating a task notifies every verified member via
# the voice-task service; the member pages live in the staff app.

@login_required
def task_list(request):
    if not manager(request.user):raise PermissionDenied
    from django.db.models import Q
    from core.models import VoiceTask
    tasks=(VoiceTask.objects
           .annotate(valid_completions=Count('completions',filter=Q(completions__is_valid=True)))
           .order_by('-created_at'))
    page=Paginator(tasks,25).get_page(request.GET.get('page'))
    return render(request,'editorial/tasks.html',{'page':page})

@login_required
def task_new(request):
    if not manager(request.user):raise PermissionDenied
    from core.services import voice_tasks as voice_task_service
    form=VoiceTaskForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        task=form.save(commit=False)
        task.actions=form.selected_actions()
        task.created_by=request.user
        try:
            task.full_clean()
        except ValidationError as exc:
            for field,texts in exc.message_dict.items():
                for text in texts:
                    form.add_error(field if field in form.fields else None,text)
        else:
            task.save()
            voice_task_service.notify_task_created(task)
            Audit.objects.create(actor=request.user,action='VOICE_TASK_CREATED',detail={'task_id':task.pk})
            messages.success(request,'Task created. Members have been notified.')
            return redirect('editorial:task_list')
    return render(request,'editorial/task_form.html',{'form':form})

@login_required
@require_POST
def retry(request,pk):
    job=get_object_or_404(Job,pk=pk)
    if job.item_id:
        if not items_for(request.user).filter(pk=job.item_id).exists():raise PermissionDenied
    elif not manager(request.user):raise PermissionDenied
    with transaction.atomic():
        job=Job.objects.select_for_update().get(pk=pk)
        if job.state not in {'FAILED','BLOCKED'}:messages.error(request,'Only failed or blocked jobs can be retried.')
        elif job.item_id and job.item.state!='WAITING':messages.error(request,'The item is no longer waiting; existing human edits are protected.')
        else:
            from django.utils import timezone
            job.state='QUEUED';job.attempts=0;job.available_at=timezone.now();job.error_code='';job.save()
            Audit.objects.create(item=job.item,actor=request.user,action='JOB_RETRY_REQUESTED',detail={'job':pk})
            messages.success(request,'Queued for the next worker run. No external request was made by this page.')
    return redirect('editorial:index')
