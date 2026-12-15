"""Offline v1 sidecar. Policy, clock and verifier are trusted caller inputs."""
from pathlib import Path
from mission_gate import digest, artifact_ok

def assess(base, root, bundle, policy, rows, verify, now):
    errors = []
    states = {}
    result = dict(accepted=False, integrity=errors, states=states)
    try:
        report = base.validate_bundle(bundle, artifact_root=root, require_artifact_files=True)
        if report.violations or digest(bundle) != policy['bundle']:
            errors.append('base validation or bundle pin')
        if policy['environment'] != 'fixture' or policy['version'] != 1:
            raise ValueError('offline only')
        for field in 'project tenant run task deployment'.split():
            if not isinstance(policy[field], str) or not policy[field].strip():
                raise ValueError(field)
        records = {r['id']: r for r in bundle['records']}
        task = records[policy['task']]
        if (task['revision'] != policy['revision'] or task['record_type'] != 'task_contract'
                or records[policy['run']]['record_type'] != 'workflow_run'):
            raise ValueError('revision')
        atoms = policy['atoms']
        if not atoms or type(policy['ttl']) != int or policy['ttl'] <= 0:
            raise ValueError('scope')
        votes = {k:set() for k in atoms}
        states.update(dict.fromkeys(atoms, 'UNVERIFIED'))
        for k, a in atoms.items():
            if not k or not a['predicate'] or not a['version'] or not a['controls']:
                raise ValueError('predicate or controls')
            if not all(artifact_ok(Path(root), ref) for ref in
                       [a['subject'], *a['dependencies'], *a['controls']]):
                states[k] = 'STALE_OR_INVALIDATED'
        for row in rows:
            body = row['body']
            k = body['atom']
            if (set(body) != set('scope atom verifier version observed result time provenance'.split())
                    or body['scope'] != digest(policy) or k not in atoms
                    or not body['provenance'] or type(body['time']) != int
                    or type(body['result']) != bool or body['observed'] !=
                    ('pass' if body['result'] else 'fail')
                    or not verify(row, atoms[k]['predicate'])):
                errors.append('invalid receipt: ' + str(k))
                continue
            if not 0 <= now-body['time'] <= policy['ttl']:
                states[k] = 'STALE_OR_INVALIDATED'
            votes[k].add(body['result'])
        for k, values in votes.items():
            if states[k] == 'UNVERIFIED' and values:
                states[k] = ('CONFLICTED' if len(values)>1 else
                             'SATISFIED' if True in values else 'REFUTED')
        result['accepted'] = not errors and set(states.values()) == {'SATISFIED'}
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        errors.append('invalid contract: '+type(exc).__name__)
    return result
