"""Allowlisted dependency planner. LLMs can request a retry, never execute a tool."""
DEPS={
 'intent':set(), 'resolve_location':set(),
 'authority_lookup':{'intent','resolve_location'},
 'search_incidents':{'intent','resolve_location'},
 'compare_evidence':{'search_incidents'},
 'accountability_check':{'compare_evidence'},
 'assess_risk':{'intent','resolve_location','accountability_check'},
 'policy':{'authority_lookup','compare_evidence','assess_risk'},
}
ALL=set(DEPS)
def invalidated(failures):
    roots=set(failures or [])
    if not roots or not roots<=ALL:
        return set(ALL)
    dirty=set(roots)
    while True:
        expanded=dirty|{stage for stage,deps in DEPS.items() if deps&dirty}
        if expanded==dirty:return dirty
        dirty=expanded
def retry_record(failures,reason,attempt):
    dirty=invalidated(failures)
    return dirty,{'reason':reason,'failed_skills':list(failures or []),'invalidated':sorted(dirty),'reusable':sorted(ALL-dirty),'attempt':attempt}
