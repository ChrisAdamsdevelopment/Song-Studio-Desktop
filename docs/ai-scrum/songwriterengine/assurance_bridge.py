"""Caller supplies an immutable policy pin, registry, base module and clock."""
from assurance import assess
from mission_gate import digest, evaluate_dependencies

def bridge(base,root,bundle,policy,pin,mission,rows,authority,now):
    result=dict(complete=False,production_verified=False,launch_authorized=False,
                route='Alpha',errors=['restore approved scope'])
    try:
        if digest(policy)!=pin:
            return result
        groups=policy['groups']
        atoms=policy['atoms']
        if (not groups or any(type(v)!=list or not v or len(set(v))!=len(v)
                              for v in groups.values())
                or set().union(*groups.values())!=set(atoms)):
            return result
        report=assess(base,root,bundle,policy,rows,authority.evidence,now)
        result.update(report)
        criteria={k:[dict(id=i,rule=atoms[i]) for i in ids] for k,ids in groups.items()}
        scope=dict(mission_id=policy['run'],objective=policy['objective'],
                   criteria=criteria,dependencies={})
        reviews={}
        for k,ids in groups.items():
            deps={ref['path']:ref for i in ids for ref in atoms[i]['dependencies']}
            scope['dependencies'][k]=sorted(deps)
            if all(report['states'].get(i)=='SATISFIED' for i in ids):
                reviews[k]=dict(decision='accept',mission_id=policy['run'],deliverable=k,
                                reviewer='fixture-registry',criterion_sha256=digest(criteria[k]),
                                artifacts=[atoms[i]['subject'] for i in ids],
                                dependencies=list(deps.values()))
        gate=evaluate_dependencies(root,mission,scope,reviews,required=set(groups))
        result.update(gate)
        result['complete']=gate['complete'] and report['accepted']
        result['actions']={k:{'UNVERIFIED':'coordinator: collect qualified receipt',
                               'REFUTED':'Gamma: repair and retest',
                               'CONFLICTED':'Beta: resolve conflicting observations',
                               'STALE_OR_INVALIDATED':'coordinator: refresh and reverify'}[v]
                           for k,v in report['states'].items() if v!='SATISFIED'}
        result['route']=('complete fixture' if result['complete'] else
                         'Alpha' if gate['errors'] else 'coordinator')
    except (KeyError,TypeError,ValueError,AttributeError):
        result.update(complete=False,errors=['malformed policy or mission'])
    return result

def fixture_mission(p):
    return dict(mission_id=p['run'],objective=p['objective'],
                deliverables=[dict(id=k,acceptance=[dict(id=i,rule=p['atoms'][i]) for i in ids])
                              for k,ids in p['groups'].items()])
