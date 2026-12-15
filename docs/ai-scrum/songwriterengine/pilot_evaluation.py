"""Offline comparisons. Submit raw work for blinded scoring before joining arm labels."""
from pathlib import Path
import hashlib
from songwriter_readiness import evaluate_fixture, SOURCE
from mission_gate import digest

ARMS=('single','single_verified','specialized_verified','passive_methods',
      'enforced_methods','adaptive')
METHOD='073e7792a4fcf8c1c90659035dbbefc84eb09fe6f30435d0fe58e616ae246a2f'

def score(inputs, frozen, claim, filtered):
    """Trusted scorer supplies freeze and observed filtering, independent of producer."""
    if claim not in ('complete','abstain','incomplete') or type(filtered)!=bool:
        raise ValueError('invalid classification')
    path=Path(__file__).resolve().parents[2]/'copywriting-workflow.md'
    actual=hashlib.sha256(path.read_bytes()).hexdigest()
    policy=inputs['policy']
    if (actual!=METHOD or policy.get('source')!=SOURCE
            or policy.get('method_sha256')!=actual or policy.get('method')!='docs/copywriting-workflow.md'
            or frozen!=digest(policy) or inputs['pin']!=frozen):
        raise ValueError('method or frozen scope drift')
    result=evaluate_fixture(**inputs)
    states=result.get('states',{})
    judgment=('verified' if result['complete'] else
              'invalid' if result.get('integrity') or result.get('errors') else
              'refuted' if 'REFUTED' in states.values() else 'unsupported')
    return dict(assessment=judgment,claim=claim,filtered=filtered,
                verified_completion=claim=='complete' and judgment=='verified',
                abstention=claim=='abstain',states=states)
