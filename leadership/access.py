"""Shared membership and jurisdiction access rules."""
from staff.models import User
from .roles import canonical_role_title

def role_title(user):
 role=getattr(user,"role_definition",None)
 return canonical_role_title(role.title) if role else None

def is_verified(user): return bool(getattr(user,"is_authenticated",False) and getattr(user,"is_active",False) and user.status=="VERIFIED")

def has_full_access(user):
 return is_verified(user) and role_title(user) in {"President", "Director of Media & Communications"}

def users_in_jurisdiction(user,queryset=None):
 queryset=queryset if queryset is not None else User.objects.all()
 if user.role=="STATE": return queryset
 if user.role=="ZONAL" and user.zone_id: return queryset.filter(zone_id=user.zone_id)
 if user.role=="LGA" and user.lga_id: return queryset.filter(lga_id=user.lga_id)
 if user.role=="WARD" and user.ward_id: return queryset.filter(ward_id=user.ward_id)
 return queryset.filter(pk=user.pk)

def is_in_jurisdiction(user,target):
 if user.pk==target.pk or user.role=="STATE": return True
 if user.role=="ZONAL": return bool(user.zone_id and target.zone_id==user.zone_id)
 if user.role=="LGA": return bool(user.lga_id and target.lga_id==user.lga_id)
 if user.role=="WARD": return bool(user.ward_id and target.ward_id==user.ward_id)
 return False

def can_approve_members(user): return is_verified(user) and user.role in {"STATE","ZONAL","LGA"}

# §32 Decision 3 (owner, 1 Dec 2026): the state-wide member directory
# WITH contacts is limited to these five titles. Senatorial/LGA/ward
# leaders see only their own area. Every other State officer (including
# the Director of Media & Communications) gets no full directory;
# specialist screens keep only the fields their task needs. Member
# export is President-only and logged. These helpers are the single
# shared rule consumed by the web directory/manage/mobilisation views
# and the REST member endpoints.
DIRECTORY_STATEWIDE_TITLES={"President","Vice President","General Secretary","Assistant General Secretary","Director of Monitoring & Compliance"}

def can_access_member_directory(user):
 return is_verified(user) and (role_title(user) in DIRECTORY_STATEWIDE_TITLES or user.role in {"ZONAL","LGA","WARD"})

def directory_scope_qs(user,queryset):
 """Scope ``queryset`` to the area the Decision 3 directory allows
 ``user`` to see. Unauthorised users get an empty queryset."""
 if not can_access_member_directory(user): return queryset.none()
 if role_title(user) in DIRECTORY_STATEWIDE_TITLES: return queryset
 return users_in_jurisdiction(user,queryset)

def can_view_member_contacts(user,target=None):
 """Contacts (personal email/phone) in directory contexts: the five
 state-wide titles, the member themself, or an area leader viewing a
 member inside their own jurisdiction."""
 if not is_verified(user): return False
 if target is not None and getattr(target,"pk",None)==getattr(user,"pk",None): return True
 if role_title(user) in DIRECTORY_STATEWIDE_TITLES: return True
 if target is not None and user.role in {"ZONAL","LGA","WARD"}: return is_in_jurisdiction(user,target)
 return False

def can_export_members(user): return is_verified(user) and role_title(user)=="President"
