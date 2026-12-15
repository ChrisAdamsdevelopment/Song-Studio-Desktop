"""Unrun protocol. Keep blinded measurements apart from treatment and filtering."""
from copy_execution import BASE, SOURCE, METHOD
from mission_gate import digest

ARMS = {
    'A': ('single','unavailable','off'),
    'B': ('single','passive','off'),
    'C': ('single','required','on'),
    'D': ('specialized','required','on'),
}
TASKS = {
    'exclude': ('Copy excludes','Clarify which field is copied. Preserve the callback.'),
    'style': ('Copy style','Clarify what style text is copied. Preserve the callback.'),
}
MEASURES = ('quality_1_to_5','claims_checked','claims_supported','owner_rework_minutes',
            'task_complete','latency_ms','cost_microusd')


def assignment(task,arm):
    old,goal = TASKS[task]
    agents,access,gate = ARMS[arm]
    brief = dict(source=SOURCE,revision=BASE,control=old,goal=goal)
    return dict(brief=brief,block=digest(brief),agents=agents,access=access,
                gate=gate,method=None if arm=='A' else METHOD)


def score_raw(artifact_hash, **values):
    """Use independent pre-filter ratings. None means unmeasured, never zero."""
    if set(values)-set(MEASURES):
        raise ValueError('unexpected measure or arm leak')
    data = {key:values.get(key) for key in MEASURES}
    for key,value in data.items():
        if value is None:
            continue
        if key=='task_complete':
            if type(value)!=bool:
                raise ValueError(key)
        elif type(value)!=int or value<0 or key=='quality_1_to_5' and not 1<=value<=5:
            raise ValueError(key)
    n,s = data['claims_checked'],data['claims_supported']
    if s is not None and (n is None or s>n):
        raise ValueError('claim counts')
    return dict(raw=artifact_hash,accuracy=s/n if n and s is not None else None,**data)


def join_after_scoring(score, task, arm, retrieved, applied, withheld):
    return dict(score=score,task=assignment(task,arm),arm=arm,retrieved=retrieved,
                independently_verified_application=applied,gate_withheld=withheld)
