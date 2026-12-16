"""Independent bounded rubric. No model call, human identity or signing authority."""
import re
from mission_gate import digest


def critique(task, text, candidate, observations):
    words=set(re.findall('[a-z]+',text.lower()))
    problems=[]
    if task['task']=='style.exclude.label':
        if not words.intersection({'copy','clipboard'}) or not words.intersection(
                {'exclusions','excluded','excludes','exclude'}):
            problems.append('Action or object unclear')
        findings=dict(clarity='Action and object fit on one line.',
                      consistency='Parallel to Copy style. Exclude (optional) and Exclude copied use a different noun form.',
                      accuracy='Clipboard roundtrip covers only the exclusion field.',
                      intent='Separate reuse of unwanted sounds. No generation step.')
    else:
        if not words.intersection({'title','idea','ideas','name','brief','describe'}):
            problems.append('Missing starting input')
        if not words.intersection({'choose','pick','select','decide'}):
            problems.append('Starting view choice unclear')
        if not words.intersection({'lyrics','style','overview','view','screen','where'}):
            problems.append('Missing destination')
        findings=dict(clarity='Input and starting choice are identified. An idea is optional.',
                      consistency='Compare named views with the selector. Only Style was exercised.',
                      accuracy='Form routes to an empty working copy in the stubbed flow.',
                      intent='Orient a creator before entering a workspace. No generated music observed.')
    if words.intersection({'generate','generates','generated','automatic','automatically',
                           'finished','instantly','publishes','sends','guaranteed','free','required'}):
        problems.append('Unsupported outcome or requirement')
    return dict(reviewer='deterministic-rubric-v1',scope=digest(task),subject=candidate,
                observed=digest(observations),findings=findings if not problems else {},
                problems=problems,model=False,human=False)
