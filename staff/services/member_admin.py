"""Authoritative member visibility and application decision rules."""
from dataclasses import dataclass
from django.db import transaction
from django.utils import timezone
from leadership.access import can_approve_members,is_in_jurisdiction,users_in_jurisdiction,role_title,has_full_access
from leadership.models import RoleDefinition
from staff.models import User
from staff.services.vacancy import seat_is_filled

ENFORCE_TIER_CEILING=True
TIER_RANK={"GENERAL":0,"WARD":1,"LGA":2,"ZONAL":3,"STATE":4}
PENDING_STATUSES=("PENDING","UNDER_REVIEW")

class MemberDecisionError(Exception):
 def __init__(self,code,message): self.code=code; self.message=message; super().__init__(message)

def pending_applicants_qs(viewer):
 base=User.objects.filter(status__in=PENDING_STATUSES,is_superuser=False).select_related("role_definition","zone","lga","ward").order_by("-created_at")
 return users_in_jurisdiction(viewer,base) if can_approve_members(viewer) else base.none()

def members_qs(viewer):
 # §31 (owner, 1 Dec 2026): rejected applicants and dismissed members
 # are not members — they never appear in member lists (the API
 # members endpoint, member detail and mobilisation all read through
 # here). Their records stay in the database for audit, reachable
 # through the pending/applicant and admin surfaces, not this list.
 base=User.objects.filter(is_superuser=False).exclude(status__in=("REJECTED","DISMISSED")).select_related("role_definition","zone","lga","ward").order_by("last_name","first_name","id")
 return users_in_jurisdiction(viewer,base) if viewer.role in {"STATE","ZONAL","LGA","WARD"} else base.filter(pk=viewer.pk)

def directory_members_qs(viewer):
 # §32 Decision 3: the member directory (web manage/directory lists,
 # search and the REST member endpoints) is scoped by the shared
 # leadership.access directory rules on top of the §31 member list:
 # the five state-wide titles see everyone, area leaders only their
 # own area, other State officers (incl. the Media Director) nothing.
 from leadership.access import directory_scope_qs
 return directory_scope_qs(viewer,members_qs(viewer))

def assert_can_decide(approver,applicant):
 if not can_approve_members(approver): raise MemberDecisionError("permission_denied","Your role cannot decide membership applications.")
 if applicant.is_superuser or not is_in_jurisdiction(approver,applicant): raise MemberDecisionError("outside_jurisdiction","This applicant is outside your jurisdiction.")
 if applicant.status not in PENDING_STATUSES: raise MemberDecisionError("invalid_status","This application is no longer pending.")
 applicant_tier=applicant.role_definition.tier if applicant.role_definition else applicant.role
 # §32 Decision 1: the Director of Media & Communications no longer
 # approves State-level applicants.
 if applicant_tier=="STATE" and role_title(approver) not in {"President","Vice President"}:
  raise MemberDecisionError("tier_ceiling","Only the President or Vice President may approve State applicants.")
 if ENFORCE_TIER_CEILING and TIER_RANK.get(approver.role,-1)<TIER_RANK.get(applicant_tier,99):
  raise MemberDecisionError("tier_ceiling","You cannot approve an applicant above your tier.")

def decide_application(approver,applicant_id,decision,reason=""):
 if decision not in {"approve","reject"}: raise MemberDecisionError("invalid_decision","Decision must be approve or reject.")
 with transaction.atomic():
  applicant=User.objects.select_for_update(of=("self",)).select_related("role_definition","zone","lga","ward").get(pk=applicant_id)
  assert_can_decide(approver,applicant)
  if decision=="approve":
   if applicant.role_definition_id:
    RoleDefinition.objects.select_for_update().get(pk=applicant.role_definition_id)
   if applicant.role_definition and seat_is_filled(applicant.role_definition,applicant.zone,applicant.lga,applicant.ward):
    raise MemberDecisionError("seat_filled","This position is already filled.")
   applicant.status="VERIFIED"; applicant.approved_by=approver; applicant.date_approved=timezone.now()
   applicant.save(update_fields=["status","approved_by","date_approved","updated_at"])
   from core.notifications import notify
   notify(applicant,notif_type="SUCCESS",title="Membership Approved",message="Congratulations! Your KPN membership has been approved.",link="/account/dashboard/",event="MEMBER_APPROVED",target_type="member",target_id=applicant.id)
   # Branded approval email (owner request 2026-10-30), sent only after
   # the approval transaction commits, and never allowed to break the
   # approval itself if delivery fails.
   def _send_approval_email(applicant_id=applicant.id):
    try:
     from staff.emails import send_account_approved_email
     from staff.models import User as _User
     send_account_approved_email(_User.objects.get(pk=applicant_id))
    except Exception:
     import logging
     logging.getLogger(__name__).exception(
      "Approval email failed for user pk=%s; approval itself succeeded.", applicant_id)
   transaction.on_commit(_send_approval_email)
   return applicant
  applicant.status="REJECTED"
  applicant.is_active=False
  applicant.archived_at=timezone.now()
  applicant.archived_by=approver
  applicant.archive_reason=str(reason or "").strip()[:2000]
  applicant.save(update_fields=["status","is_active","archived_at","archived_by","archive_reason","updated_at"])
  return applicant
