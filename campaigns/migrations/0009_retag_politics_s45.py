# §45 — Retag clear party/election/campaign stories to the new POLITICS
# news category (owner decision, 7 Dec 2026: add Politics, keep
# Government/Governance).
#
# The list below is FIXED: it was classified by hand from the live
# published list pulled on 7 Dec 2026, title by title, under the
# owner's definitions — Politics = party, election and campaign
# stories; Government/Governance = government work, policy and
# delivery. Only clear party/election/campaign stories are listed;
# every ambiguous story was left in its existing category.
# No keyword or rule-based classification runs at deploy time.
#
# Each update is guarded on the category the story carried when the
# list was fixed, so a story an editor has since recategorised by
# hand is left untouched. The reverse migration restores each
# story's recorded original category, under the same guard.

from django.db import migrations


# (id, original category, slug) — titles in the §45 report.
RETAG = [
    (152, 'GOVERNANCE', 'apc-holds-rally-in-bunza-as-pdp-chairmen-from-10-lgas-and-2500-supporters-defect'),
    (150, 'GOVERNANCE', 'idris-pledges-roads-power-and-security-as-apc-campaigns-in-augie'),
    (148, 'GOVERNANCE', 'citizen-faults-governor-idris-over-government-house-closure-for-re-election-campaign'),
    (144, 'GOVERNANCE', 'obi-alleges-intimidation-over-cancellation-of-kebbi-town-hall-venue'),
    (143, 'GOVERNANCE', 'pdp-chairman-over-2000-supporters-join-apc-in-arewa'),
    (142, 'GOVERNANCE', 'kebbi-government-says-governor-idris-has-not-abandoned-governance-for-re-election-campaign'),
    (136, 'GOVERNANCE', 'obi-kwankwaso-woo-kebbi-voters-pledge-to-tackle-insecurity'),
    (135, 'GOVERNANCE', 'its-official-thousands-storm-kamba-as-apc-flags-off-2027-campaign-in-kebbi'),
    (128, 'GOVERNANCE', 'kebbi-arewa-for-asiwaju-campaign-gets-boost-with-21-vehicles'),
    (122, 'GOVERNANCE', 'ipman-donates-45000-litres-of-fuel-to-kebbi-apc-campaign'),
    (118, 'GOVERNANCE', 'kebbi-apc-postpones-inaugural-campaign-rally-to-december-2-over-inec-mock-election'),
    (114, 'GOVERNANCE', 'kebbi-adc-rejects-governments-thuggery-allegation-demands-probe-of-videos'),
    (112, 'GOVERNANCE', 'kebbi-government-raises-alarm-over-alleged-importation-of-armed-thugs-by-adc'),
    (104, 'GOVERNANCE', 'governor-idris-says-tinubu-will-sweep-kebbi-votes-in-2027'),
    (95, 'GOVERNANCE', 'kebbi-government-slams-adc-over-allegations-against-governor-idris'),
    (92, 'GOVERNANCE', 'kebbi-government-challenges-adc-to-prove-n627bn-revenue-claim'),
    (88, 'GOVERNANCE', 'kebbi-north-adc-senate-candidate-dismisses-rumours-of-defection-to-apc'),
    (82, 'GOVERNANCE', 'idris-hails-tinubu-supporters-after-apc-rally-in-kebbi'),
    (79, 'GOVERNANCE', 'adc-raises-alarm-over-alleged-plot-to-disrupt-tinubus-visit-to-kebbi'),
    (77, 'GOVERNANCE', 'tinubu-lands-in-birnin-kebbi-as-thousands-gather-for-apc-presidential-rally'),
    (75, 'GOVERNANCE', 'kebbi-government-mobilises-support-ahead-of-tinubu-rally'),
    (69, 'GOVERNANCE', 'arewa-for-asiwaju-inaugurates-kebbi-chapter-mobilises-for-tinubus-re-election'),
    (60, 'GOVERNANCE', 'kebbi-apc-committee-concludes-21-lga-reconciliation-tour'),
    (58, 'GOVERNANCE', 'kebbi-special-advisers-donate-11-vehicles-8-motorcycles-7000-wrappers-to-support-governor-idriss-2027-campaign'),
    (56, 'GOVERNANCE', 'kebbi-is-for-tinubu-gov-idris-assures-city-boys-movement'),
    (55, 'GOVERNANCE', 'kebbi-adc-alleges-plot-to-arrest-opposition-members-spokesperson'),
    (49, 'GOVERNANCE', 'kebbi-adc-asks-icpc-for-status-reports-on-fraud-cases'),
    (47, 'GOVERNANCE', 'governor-idris-inaugurates-apc-campaign-council-in-birnin-kebbi'),
    (44, 'GOVERNANCE', 'kebbi-lawmaker-donates-23-vehicles-225-motorcycles-to-apc-ahead-of-2027-elections'),
    (43, 'GOVERNANCE', 'opposition-adc-wont-sniff-power-in-kebbi-special-adviser'),
    (42, 'GOVERNANCE', 'governor-idris-to-inaugurate-apc-campaign-council-on-sunday'),
    (41, 'GOVERNANCE', 'adc-accuses-apc-of-selective-outrage-over-kebbi-political-violence'),
    (39, 'GOVERNANCE', 'malami-condemns-alleged-attacks-on-adc-campaign-in-kebbi'),
    (36, 'GOVERNANCE', 'apc-condemns-destruction-of-political-posters-in-kebbi'),
    (32, 'GOVERNANCE', 'atiku-flags-off-adc-campaign-in-kebbi-pledges-security-and-fuel-subsidy-restoration'),
    (20, 'GOVERNANCE', 'kebbi-government-accuses-adc-malami-of-exploiting-insecurity-for-political-gains'),
    (19, 'GOVERNANCE', 'kebbi-government-denies-ordering-demolition-of-property-claimed-by-adc-candidate-malami'),
    (9, 'GOVERNANCE', 'governor-idris-inaugurates-apc-reconciliation-committee-in-kebbi'),
    (134, 'SECURITY', 'malami-alleges-plot-to-disrupt-adc-campaign-flag-off-in-kebbi'),
    (76, 'WOMEN', 'idris-inaugurates-apc-women-campaign-council-in-kebbi-urges-pvc-mobilisation'),
    (68, 'AGRICULTURE', '2027-kebbi-farmers-group-endorses-tinubu-idris'),
    (35, 'YOUTH', 'kebbi-students-mobilise-for-tinubu-idris-inaugurate-campus-ambassadors'),
]


def forwards(apps, schema_editor):
    Campaign = apps.get_model('campaigns', 'Campaign')
    for pk, original, _slug in RETAG:
        Campaign.objects.filter(pk=pk, category=original).update(
            category='POLITICS')


def backwards(apps, schema_editor):
    Campaign = apps.get_model('campaigns', 'Campaign')
    for pk, original, _slug in RETAG:
        Campaign.objects.filter(pk=pk, category='POLITICS').update(
            category=original)


class Migration(migrations.Migration):

    dependencies = [
        ('campaigns', '0008_alter_campaign_category'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
