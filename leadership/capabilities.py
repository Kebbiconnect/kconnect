"""Role-aware capabilities shared by web and API authorization."""
from .access import can_approve_members,is_verified,role_title,has_full_access
ALL_CAPABILITIES=("VIEW_MEMBERS","REVIEW_APPLICANTS","SUBMIT_REPORTS","REVIEW_REPORTS","OVERSIGHT_REPORTS","WRITE_ARTICLES","REVIEW_ARTICLES","ALL_ARTICLES","UPLOAD_MEDIA","REVIEW_MEDIA","MANAGE_HUBS","MANAGE_PATRONS","MANAGE_REPORTERS","REVIEW_COMMUNITY_REPORTS","SUBMIT_COMMUNITY_REPORT","CREATE_ANNOUNCEMENT","VIEW_EVENTS","MANAGE_EVENTS","RECORD_ATTENDANCE","EDIT_MINUTES","MANAGE_PROGRAMS_WOMEN","MANAGE_PROGRAMS_YOUTH","MANAGE_PROGRAMS_WELFARE","MANAGE_PROGRAM_PARTICIPANTS","VIEW_FINANCE","RECORD_DONATION","VERIFY_DONATION","RECORD_EXPENSE","MANAGE_FINANCIAL_REPORTS","MANAGE_AUDIT_REPORTS","VIEW_AUDIT_REPORTS","LEGAL_REVIEW","VIEW_DISCIPLINE","CREATE_DISCIPLINE","DECIDE_DISCIPLINE","STAFF_VIEW","STAFF_ADMIN","EXPORT_MEMBERS","MANAGE_FAQ","MANAGE_OUTREACH","VIEW_WARD_MEETINGS","MANAGE_WARD_MEETINGS","MANAGE_WARD_ATTENDANCE","VIEW_OVERSIGHT","MOBILIZATION","MANAGE_STORY_RECORDS","PUBLISH_STORY_UPDATES","PERFORM_REDACTION","MANAGE_PROMISES","VERIFY_PROMISES","VIEW_INTELLIGENCE","MANAGE_SOURCES","REVIEW_INTELLIGENCE","VERIFY_INTELLIGENCE","APPROVE_INTELLIGENCE","APPROVE_SENSITIVE","MANAGE_PROJECTS","VERIFY_PROJECTS","VIEW_SECURITY_DESK","HANDLE_SECURITY_ALERTS","SUBMIT_FIELD_REPORTS","VIEW_INTELLIGENCE_REPORTS")
def capabilities_for(user):
 if not is_verified(user): return ()
 # §32 Decision 1 (owner, 1 Dec 2026): the Director of Media &
 # Communications no longer receives every capability. His set is
 # built from the same title-based rules as everyone else, plus the
 # explicit media grants below. He keeps articles, media, story
 # records, intelligence, opportunities, community initiatives,
 # advocacy, patrons, hubs, editing, members export (EXPORT_MEMBERS),
 # community report review, trusted reporters and the Security Desk.
 # He does NOT receive member governance (STAFF_ADMIN or the
 # member_admin State-tier decision path), DECIDE_DISCIPLINE, or any
 # finance capability (viewing or writing).
 title,tier=role_title(user),user.role; caps={"VIEW_EVENTS"}
 if tier in {"STATE","ZONAL","LGA","WARD"}: caps|={"VIEW_MEMBERS","SUBMIT_COMMUNITY_REPORT","CREATE_ANNOUNCEMENT","VIEW_WARD_MEETINGS"}
 # §33 (owner ruling, 2 Dec 2026): writing articles is for the
 # President and the Director of Media & Communications ONLY. No tier
 # receives WRITE_ARTICLES by default any more; the two titles below
 # are the complete list. Article REVIEW (REVIEW_ARTICLES /
 # campaigns EDITOR_ROLES) is a separate capability and is unchanged.
 if title in {"President","Director of Media & Communications"}: caps.add("WRITE_ARTICLES")
 if can_approve_members(user): caps.add("REVIEW_APPLICANTS")
 if tier in {"ZONAL","LGA","WARD"}: caps.add("SUBMIT_REPORTS")
 if tier in {"ZONAL","LGA"}: caps.add("REVIEW_REPORTS")
 if title in {"President","Director of Monitoring & Compliance"}: caps|={"REVIEW_REPORTS","OVERSIGHT_REPORTS"}
 if title in {"Director of Media & Communications","Assistant Director of Media & Communications"}: caps|={"REVIEW_ARTICLES","ALL_ARTICLES"}
 # §32 W-03: the website's article review queue (campaigns EDITOR_ROLES)
 # already allows the President; give him the matching capability.
 # §32 W-06: the General Secretary is in campaigns EDITOR_ROLES, so he
 # holds the matching capability (shortcut + API review queue).
 if title in {"President","General Secretary"}: caps.add("REVIEW_ARTICLES")
 if title in {"Director of Media & Communications","Assistant Director of Media & Communications","President","General Secretary"}: caps|={"MANAGE_STORY_RECORDS","PUBLISH_STORY_UPDATES","PERFORM_REDACTION","MANAGE_PROMISES","VERIFY_PROMISES"}
 # Statewide intelligence (Phase 1): capability mapping per Doc 07.
 if title in {"Director of Media & Communications","Assistant Director of Media & Communications"}: caps|={"VIEW_INTELLIGENCE","REVIEW_INTELLIGENCE","VERIFY_INTELLIGENCE","APPROVE_INTELLIGENCE","VIEW_INTELLIGENCE_REPORTS"}
 # Security Desk holders are exactly two titles (owner decision D6,
 # 23 Nov 2026): the Director of Media & Communications and the
 # President. No other title — including Monitoring & Compliance,
 # which Doc 07 originally proposed — holds the security-desk
 # capabilities or APPROVE_SENSITIVE.
 if title=="President": caps|={"VIEW_INTELLIGENCE","VIEW_INTELLIGENCE_REPORTS","VIEW_SECURITY_DESK","HANDLE_SECURITY_ALERTS","APPROVE_SENSITIVE"}
 # The Media Director's intelligence set includes the intelligence
 # project tracker he runs (MANAGE_PROJECTS/VERIFY_PROJECTS), as the
 # staff API project workflow has always assigned to this title.
 if title=="Director of Media & Communications": caps|={"VIEW_SECURITY_DESK","HANDLE_SECURITY_ALERTS","APPROVE_SENSITIVE","MANAGE_SOURCES","EXPORT_MEMBERS","REVIEW_REPORTS","OVERSIGHT_REPORTS","MANAGE_PROJECTS","VERIFY_PROJECTS","SUBMIT_FIELD_REPORTS"}
 if title=="Director of Monitoring & Compliance": caps|={"VIEW_INTELLIGENCE","VIEW_INTELLIGENCE_REPORTS"}
 if title=="Director of Audit & Accountability": caps|={"VIEW_INTELLIGENCE","MANAGE_PROJECTS","VERIFY_PROJECTS"}
 if title in {"Senatorial Communications Officer","LGA Communications Officer"}: caps|={"VIEW_INTELLIGENCE","REVIEW_INTELLIGENCE"}
 if tier=="LGA": caps.add("VIEW_INTELLIGENCE")
 if getattr(user,"is_trusted_reporter",False): caps.add("SUBMIT_FIELD_REPORTS")
 if title in {"Director of Media & Communications","Assistant Director of Media & Communications","Senatorial Communications Officer","LGA Communications Officer","Ward Communications Officer"}: caps.add("UPLOAD_MEDIA")
 if title=="Director of Media & Communications": caps|={"REVIEW_MEDIA","MANAGE_HUBS","MANAGE_PATRONS","MANAGE_REPORTERS","REVIEW_COMMUNITY_REPORTS"}
 if title=="President": caps|={"MANAGE_HUBS","MANAGE_PATRONS","MANAGE_REPORTERS","REVIEW_COMMUNITY_REPORTS","VIEW_AUDIT_REPORTS","DECIDE_DISCIPLINE","STAFF_ADMIN","EXPORT_MEMBERS","VIEW_OVERSIGHT"}
 if title in {"Director of Programmes & Events","Assistant Director of Programmes & Events"}: caps|={"MANAGE_EVENTS","RECORD_ATTENDANCE"}
 if title=="General Secretary": caps.add("EDIT_MINUTES")
 if title in {"Director of Women's Development","Assistant Director of Women's Development","LGA Women's Development Officer"}: caps|={"MANAGE_PROGRAMS_WOMEN","MANAGE_PROGRAM_PARTICIPANTS"}
 if title=="Director of Youth Development": caps|={"MANAGE_PROGRAMS_YOUTH","MANAGE_PROGRAM_PARTICIPANTS"}
 # §32 W-05: programme models carry zone/lga but NO ward field, and the
 # API scope (rest_api.workflow_views.scoped_programs) returns none()
 # for WARD users, so a Ward title cannot be area-limited. The Ward
 # Community Support Officer therefore does NOT hold programme powers.
 if title in {"Director of Member Support & Welfare","LGA Member Support Officer"}: caps|={"MANAGE_PROGRAMS_WELFARE","MANAGE_PROGRAM_PARTICIPANTS"}
 if title in {"President","Director of Finance","Finance Operations Officer","Director of Audit & Accountability"}: caps.add("VIEW_FINANCE")
 if title=="Director of Finance": caps|={"RECORD_DONATION","VERIFY_DONATION"}
 if title=="Finance Operations Officer": caps|={"RECORD_EXPENSE","MANAGE_FINANCIAL_REPORTS"}
 if title=="Director of Audit & Accountability": caps.add("MANAGE_AUDIT_REPORTS")
 if tier=="STATE": caps|={"VIEW_DISCIPLINE","CREATE_DISCIPLINE","STAFF_VIEW"}
 if title=="Director of Legal Affairs & Ethics": caps.add("LEGAL_REVIEW")
 if title=="Assistant General Secretary": caps.add("MANAGE_FAQ")
 if title=="Director of Public Relations & Partnerships": caps.add("MANAGE_OUTREACH")
 if title in {"Ward Community Lead","Ward Administrative Officer"}: caps|={"MANAGE_WARD_MEETINGS","MANAGE_WARD_ATTENDANCE"}
 if title in {"President","Director of Community Engagement","Assistant Director of Community Engagement"}: caps.add("MOBILIZATION")
 return tuple(cap for cap in ALL_CAPABILITIES if cap in caps)
