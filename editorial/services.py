"""Private editorial drafts and explicitly human-initiated handoffs."""
import hashlib
import json
from datetime import date
from urllib.parse import urlsplit
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.html import escape
from django.utils.text import slugify
from .access import editor, items_for, manager
from .models import Audit, Delivery, Item, Job
from .fetch import canonical, FetchError

REPORT_FIELDS=('title','content')
COMMUNITY_FIELDS=('what_happened','who_was_involved','why_is_it_important')

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()

def snapshot(report):
    fields=REPORT_FIELDS if report._meta.model_name=='report' else COMMUNITY_FIELDS
    data={field:getattr(report,field) for field in fields}
    if 'title' not in data:data['title']='Community report'
    return data

def source_fingerprint(item): return fingerprint(item.original)

def queue_report(report):
    if not settings.KPN_EDITORIAL_ENABLED:return None
    community=report._meta.model_name=='communityreport'
    if report.status!=('PENDING' if community else 'SUBMITTED'):return None
    if not community and report.parent_report_id:return None  # Already consolidated by the existing approval chain.
    original=snapshot(report)
    key=f'{report._meta.model_name}:{report.pk}:'+fingerprint(original)[:48]
    defaults={'kind':'COMMUNITY_EDIT' if community else 'REPORT_EDIT','title':original['title'][:300],'original':original}
    defaults['community_report' if community else 'report']=report
    item,created=Item.objects.get_or_create(key=key,defaults=defaults)
    if created:
        Job.objects.create(key='generate:'+key,kind='GENERATE',item=item)
        Audit.objects.create(item=item,action='SUBMISSION_QUEUED')
    return item

def source_current(item):
    if item.kind not in {'REPORT_EDIT','COMMUNITY_EDIT'}:return True
    report=item.report if item.kind=='REPORT_EDIT' else item.community_report
    if report is None:return False
    report.refresh_from_db()
    pending=report.status in ({'SUBMITTED','UNDER_REVIEW'} if item.kind=='REPORT_EDIT' else {'PENDING','UNDER_REVIEW'})
    return pending and snapshot(report)==item.original

def recipients(item):
    from staff.models import User
    if item.kind=='REPORT_EDIT':
        return User.objects.filter(pk=item.report.submitted_to_id,is_active=True,status='VERIFIED') if item.report else User.objects.none()
    from .access import EDITORS
    return User.objects.filter(is_active=True,status='VERIFIED',role='STATE',role_definition__title__in=EDITORS)

def notify_ready(item):
    if not settings.KPN_EDITORIAL_NOTIFICATIONS:return
    from core.notifications import notify
    for user in recipients(item):
        with transaction.atomic():
            delivery,created=Delivery.objects.get_or_create(item=item,user=user)
            if created:
                notify(user,title='KPN Editorial Assistant: review needed',message=f'{item.get_kind_display()}: {item.title}',link=f'/editorial/items/{item.pk}/',event='EDITORIAL_REVIEW',target_type='editorial_item',target_id=item.pk)

def community_report_reviewers():
    """The users who review community reports: verified, active
    members holding the REVIEW_COMMUNITY_REPORTS capability (in
    practice the Director of Media & Communications and the
    President) — the same set the review queue is gated on."""
    from staff.models import User
    from leadership.capabilities import capabilities_for
    return [user for user in User.objects.filter(is_active=True,status='VERIFIED',is_superuser=False)
            if 'REVIEW_COMMUNITY_REPORTS' in capabilities_for(user)]

def notify_community_report_submitted(report):
    """Tell the community-report reviewers a new report is waiting
    (§31, owner 1 Dec 2026: a submitted report must notify the
    appropriate role so nothing is missed). Mirrors the §26 approver
    notifications: fired once, at submission, and never allowed to
    break the submission itself."""
    try:
        reviewers=community_report_reviewers()
        if not reviewers:return
        from core.notifications import notify_many
        reporter=(report.reporter_name or '').strip() or 'A community member'
        location=(report.location_details or '').strip()
        message=f'{reporter} reported a {report.get_category_display()} issue'
        if location:message+=f' at {location}'
        message+='. Waiting for review.'
        notify_many(reviewers,'ACTION','New community report to review',message,
                    link=f'/account/community-report-review/{report.pk}/',
                    event='COMMUNITY_REPORT_SUBMITTED',target_type='community_report',target_id=report.pk)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('notify_community_report_submitted failed for report pk=%s',report.pk)

def unique_slug(model,title):
    base=slugify(title)[:280] or 'kpn-editorial'
    suffix=1;slug=base
    while model.objects.filter(slug=slug).exists():suffix+=1;slug=f'{base}-{suffix}'
    return slug

@transaction.atomic
def save_review(user,item_id,data,version):
    if not items_for(user).filter(pk=item_id).exists():raise PermissionDenied
    item=Item.objects.select_for_update().get(pk=item_id)
    if item.state not in {'WAITING','REVIEW'}:raise ValidationError('This item has already been handed off or closed.')
    if item.version!=version:raise ValidationError('This draft changed. Reload before saving.')
    allowed={'title','body','category','provider','requirements','benefits','application_link','deadline','content','what_happened','who_was_involved','why_is_it_important','notes','lga','signal_category','signal_confidence','signal_observation','signal_horizon','who_is_affected','why_it_matters','what_is_unknown','signal_change_condition','what_to_watch','where_and_when','verification_note','video_url','tags'}
    # Source boxes (§48, owner 10 Dec 2026): source_name/source_url are
    # item attribution, not draft content — they are popped out of the
    # draft payload and persisted where the publish paths read them
    # (item.source_url; original['source_name'] via source_name_for).
    # Absent keys leave the item's source untouched; present-but-empty
    # clears it (the owner emptying the box).
    data=dict(data)
    source_url=data.pop('source_url',None)
    source_name=data.pop('source_name',None)
    if source_url is not None:
        if not isinstance(source_url,str) or len(source_url)>1000:raise ValidationError('Invalid source link.')
        source_url=source_url.strip()
        if source_url:
            from django.core.validators import URLValidator
            try:URLValidator(schemes=['http','https'])(source_url)
            except ValidationError:raise ValidationError('Enter a valid source link (https://...).')
    if source_name is not None and not isinstance(source_name,str):raise ValidationError('Invalid source name.')
    # §58: tags is the one list field (tag names from the desk
    # selector or the app); absent preserves the draft's tags.
    tags=data.pop('tags',None)
    if tags is not None and (not isinstance(tags,list) or len(tags)>10 or any(not isinstance(t,str) or len(t)>60 for t in tags)):raise ValidationError('Invalid draft fields.')
    if any(k not in allowed or not isinstance(v,str) or len(v)>20000 for k,v in data.items()):raise ValidationError('Invalid draft fields.')
    if tags is not None:
        data['tags']=['Sports' if t.strip().casefold()=='sports' else t.strip() for t in tags if t.strip()]
    elif isinstance(item.draft,dict) and item.draft.get('tags'):
        data['tags']=item.draft['tags']
    if not data.get('title','').strip() or len(data['title'])>300:raise ValidationError('A title of at most 300 characters is required.')
    # Video link (§57): validated + canonicalised like every other
    # entry point; Instagram/other sites refuse the save with the
    # plain message. Absent (app desk) preserves the draft's video,
    # present-but-empty clears it — same contract as the image.
    if 'video_url' in data:
        if not isinstance(data['video_url'],str):raise ValidationError('Invalid video link.')
        from core.video import VideoError, parse_video_url
        try:
            _ref=parse_video_url(data['video_url'])
        except VideoError as _exc:
            raise ValidationError(_exc.message)
        data['video_url']=_ref.canonical_url if _ref else ''
    elif isinstance(item.draft,dict) and item.draft.get('video_url'):
        data['video_url']=item.draft['video_url']
    # §49: the desk form has no image box, so a desk edit must not drop
    # the brain-supplied featured image from the stored draft — carry
    # it over unless the save explicitly replaces it.
    for _img_field in ('image_base64','image_url'):
        if _img_field not in data and isinstance(item.draft,dict) and item.draft.get(_img_field):
            data[_img_field]=item.draft[_img_field]
    item.draft=data;item.title=data['title'];item.state='REVIEW';item.reviewed_by=user;item.version+=1
    if source_url is not None:item.source_url=source_url
    if (source_url is not None or source_name is not None) and item.kind not in {'REPORT_EDIT','COMMUNITY_EDIT'}:
        # Never rewrite a report item's original: its fingerprint is
        # the source_current guard for apply. For publishing kinds the
        # original copy is synced too, because publish.py falls back
        # to original['source_url'] — an owner clearing the box must
        # not see the old link resurrect at publish.
        original=dict(item.original or {})
        if source_url is not None:original['source_url']=source_url
        if source_name is not None:original['source_name']=source_name.strip()[:200]
        item.original=original
    item.save()
    detail={'version':item.version}
    if source_url is not None or source_name is not None:detail['source_edited']=True
    Audit.objects.create(item=item,actor=user,action='DRAFT_EDITED',detail=detail)
    return item

@transaction.atomic
def act(user,item_id,action,version,confirmed=False):
    if not items_for(user).filter(pk=item_id).exists():raise PermissionDenied
    item=Item.objects.select_for_update().get(pk=item_id)
    if item.version!=version:raise ValidationError('This item changed. Reload first.')
    if item.state not in {'REVIEW','WAITING'}:raise ValidationError('This item is already closed or handed off.')
    if action=='dismiss':
        item.state='DISMISSED'
    elif action=='handoff':
        if not editor(user) or item.kind not in {'NEWS','OPPORTUNITY','VOICE','SIGNAL','IMPACT'}:raise PermissionDenied
        if not confirmed:raise ValidationError('Confirm that you checked the sources and facts.')
        if item.original.get('synthetic'):raise ValidationError('Synthetic test drafts cannot be handed off or published.')
        d=item.draft
        if not d.get('title') or not d.get('body'):raise ValidationError('Review a completed draft first.')
        # §31 (owner, 1 Dec 2026): a handoff whose content goes LIVE
        # lands in the terminal APPLIED state (reviewed & published);
        # a handoff that only passes the item to the newsroom workflow
        # (a PENDING article) stays HANDED_OFF.
        published_live=False
        if item.kind in {'VOICE','SIGNAL','IMPACT'}:
            # Desk publishing (29 Nov 2026): these kinds publish through
            # the same brain publish path the automation uses, so the
            # desk and the brain can never diverge. publish_brain_item
            # sets the item APPLIED (§31), increments its version, closes
            # its jobs and writes its publish audit row; the desk adds
            # the reviewer and its own HANDOFF audit row, mirroring the
            # NEWS/OPPORTUNITY bookkeeping below.
            from .brain import BrainError as _BrainError
            from .publish import publish_brain_item as _publish_brain_item
            try:_publish_brain_item(item)
            except _BrainError as _exc:
                from .brain import publish_error_message as _pem
                raise ValidationError(_pem(_exc.code))
            item.refresh_from_db()
            item.reviewed_by=user;item.save(update_fields=['reviewed_by'])
            Audit.objects.create(item=item,actor=user,action='HANDOFF',detail={'version':item.version})
            return item
        if item.kind=='NEWS':
            from campaigns.models import Campaign
            category=d.get('category','GENERAL')
            if category not in dict(Campaign.CATEGORY_CHOICES):raise ValidationError('Select an existing KPN news category.')
            paragraphs=[p.strip() for p in d['body'].split('\n') if p.strip()]
            source_line=f'Source: {item.source_url}' if item.source_url else ''
            blocks=[{'type':'paragraph','data':{'text':str(escape(p))}} for p in paragraphs]
            from campaigns.source_backfill import name_from_url as _nfu, source_name_for as _snf
            _src_name=(_snf(item) or _nfu(item.source_url)) if item.source_url else ''
            # With auto-publish on (owner decision 2026-10-30), a handoff
            # from the editorial desk is the final step: the article goes
            # straight to PUBLISHED instead of sitting in the newsroom
            # PENDING queue, where it could not be edited or submitted
            # again ("Only draft articles can be submitted for review").
            auto=settings.KPN_EDITORIAL_AUTO_PUBLISH
            published_live=auto
            from .brain import resolve_lga as _resolve_lga
            from .publish import _primary_lga as _primary_lga, _additional_lga_rows as _additional_lga_rows
            item.article=Campaign.objects.create(author=user,title=d['title'],slug=unique_slug(Campaign,d['title']),content=str(escape(d['body']))+'\n\n'+str(escape(source_line)),content_json={'blocks':blocks},category=category,lga=_primary_lga(d),status='PUBLISHED' if auto else 'PENDING',published_at=timezone.now() if auto else None,approved_by=user if auto else None,verification_status='DEVELOPING',reporter_credit='KPN_EDITORIAL',source_url=(item.source_url or '')[:500],source_name=_src_name,what_happened=d.get('what_happened',''),where_and_when=d.get('where_and_when',''),why_it_matters=d.get('why_it_matters',''),verification_note=d.get('verification_note',''),video_url=d.get('video_url',''))
            item.article.apply_tag_names(d.get('tags') or [])
            _additional_lga_rows(item.article,d)
            # §49: attach the draft's featured image on the desk path too
            # (it was silently dropped, publishing the story imageless).
            # A supplied image that cannot attach fails the handoff
            # cleanly and the item stays in REVIEW for retry.
            from .brain import BrainError as _BrainError2
            from .publish import _attach_image as _attach_image
            try:_attach_image(item.article,d)
            except _BrainError2 as _exc:
                from .brain import publish_error_message as _pem2
                raise ValidationError(_pem2(_exc.code))
            if auto:
                # KPN Media Phase 1: a handoff that publishes immediately
                # must allocate the permanent Story ID inside this
                # transaction; failure rolls the handoff back so nothing
                # is left half-published.
                from story_intelligence.services import allocate_story_id as _allocate_story_id
                from story_intelligence.services import ensure_consent_for_publish as _ensure_consent, ConsentRequiredError as _ConsentRequiredError
                try:
                    _ensure_consent(item.article)
                except _ConsentRequiredError as _consent_exc:
                    raise ValidationError(str(_consent_exc))
                try:
                    _allocate_story_id(item.article)
                    item.article.save(update_fields=['story_id'])
                except Exception:
                    raise ValidationError('Story ID allocation failed; nothing was published. Please try again.')
                # Owner (27 Nov 2026): all members get an app
                # notification when a new story is posted.
                from core.notifications import notify_all_members as _notify_all
                _art=item.article
                transaction.on_commit(lambda aid=_art.pk, title=_art.title, slug=_art.slug: _notify_all(
                    'NEW_ARTICLE', 'New story on KPN', title,
                    link=f'/campaigns/article/{slug}/', target_type='article', target_id=aid))
        else:
            from leadership.capabilities import capabilities_for
            if not user.is_superuser and 'MANAGE_HUBS' not in capabilities_for(user):raise PermissionDenied
            from core.models import Opportunity
            if d.get('category') not in dict(Opportunity.CATEGORY_CHOICES):raise ValidationError('Select an existing opportunity category.')
            if not d.get('provider','').strip():raise ValidationError('Confirm the opportunity provider.')
            try:link=canonical(d.get('application_link',''))
            except (FetchError,ValueError):raise ValidationError('Confirm a valid HTTPS application link.')
            try:deadline=date.fromisoformat(d['deadline']) if d.get('deadline') else None
            except ValueError:raise ValidationError('Use YYYY-MM-DD for the deadline, or leave blank.')
            if deadline and deadline<timezone.localdate():raise ValidationError('This application deadline has passed.')
            if len(link)>200:raise ValidationError('The application URL exceeds the existing opportunity field limit (200 characters).')
            item.opportunity=Opportunity.objects.create(title=d['title'],slug=unique_slug(Opportunity,d['title']),category=d['category'],provider=d['provider'][:200],description=d['body']+'\n\nSource: '+item.source_url,requirements=d.get('requirements',''),benefits=d.get('benefits',''),application_link=link,deadline=deadline,status='OPEN',video_url=d.get('video_url',''))
            published_live=True
            # §31 (owner, 1 Dec 2026): a desk-handed-off opportunity is
            # live the moment it is created — members are notified,
            # exactly as on the brain publish path.
            from core.notifications import notify_all_members as _notify_all_opp
            _opp=item.opportunity
            transaction.on_commit(lambda oid=_opp.pk, title=_opp.title, slug=_opp.slug: _notify_all_opp(
                'NEW_OPPORTUNITY', 'New opportunity on KPN', title,
                link=f'/opportunities/{slug}/', target_type='opportunity', target_id=oid))
        item.state='APPLIED' if published_live else 'HANDED_OFF'
    elif action=='apply':
        if item.kind not in {'REPORT_EDIT','COMMUNITY_EDIT'}:raise PermissionDenied
        if not confirmed:raise ValidationError('Confirm you compared the edit with the original.')
        report=item.report if item.kind=='REPORT_EDIT' else item.community_report
        report=type(report).objects.select_for_update().get(pk=report.pk)
        if not source_current(item):raise ValidationError('The report was edited or reviewed after this suggestion. Nothing was changed.')
        fields=REPORT_FIELDS if item.kind=='REPORT_EDIT' else COMMUNITY_FIELDS
        for field in fields:
            value=item.draft.get(field)
            if not isinstance(value,str) or (field in {'title','content','what_happened'} and not value.strip()):raise ValidationError('The edited report is incomplete.')
            if field=='title' and len(value)>300:raise ValidationError('Report title is too long.')
            setattr(report,field,value)
        # Preserve status, approval fields, attribution and the original snapshot in Item.
        report.save(update_fields=list(fields));item.state='APPLIED'
    else:raise ValidationError('Unknown action.')
    item.reviewed_by=user;item.version+=1;item.save()
    Job.objects.filter(item=item,state__in=['QUEUED','BLOCKED']).update(state='DONE',error_code='closed_by_human')
    Audit.objects.create(item=item,actor=user,action=action.upper(),detail={'version':item.version})
    return item


def article_text(article):
    from .fetch import readable
    content=article.content or ''
    if not content and isinstance(article.content_json,dict):
        def strings(value):
            if isinstance(value,str):return [value]
            if isinstance(value,list):return [t for x in value for t in strings(x)]
            if isinstance(value,dict):return [t for key,v in value.items() if key in {'text','content','items'} for t in strings(v)]
            return []
        content='\n'.join(t for block in article.content_json.get('blocks',[]) if isinstance(block,dict) for t in strings(block.get('data',{})))
    return readable(content.encode())[:24000]
