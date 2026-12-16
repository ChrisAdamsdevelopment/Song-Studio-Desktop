"""Readiness v1. Source inventory is advisory and never a verification input."""
from assurance_bridge import bridge, digest

SOURCE='bbbb1d95e5bcac035ead957df6ea2a643fe17410'
DOMAIN='https://songwriterengine.com'
# Each name describes the observation required from a qualified independent check.
CHECKS={
 'B.staging': """google.new_customer_provisioned google.returning_same_account
 session.authenticated session.logged_out_denied workspace.cross_tenant_denied
 song.foreign_read_denied song.foreign_write_denied revision.foreign_read_denied
 revision.foreign_write_denied export.foreign_denied account.manage_own
 data.export_complete data.deletion_policy_reviewed data.deletion_executed
 research.private_records_hidden research.private_tools_denied
 copy.method_discovered copy.method_selected copy.method_delivered copy.method_invoked
 copy.output_produced copy.application_verified assistant.registered_tool_invoked
 assistant.consent_checked lyrics.protected_text_unchanged revision.saved_after_reload
 revision.history_restorable""",
 'C.stripe_test': """checkout.test_mode checkout.server_price checkout.account_bound
 trial.five_days trial.no_repeat renewal.entitlement_updated renewal.failure_handled
 cancellation.period_end cancellation.access_revoked promo.founder_allowed
 promo.other_denied portal.customer_bound webhook.signature_checked webhook.replay_safe""",
 'D.production_config': """release.commit_matches release.domain_matches config.owner_restriction
 config.provider_mode_checked config.no_unapproved_charge""",
 'E.restricted_live': """human.canary_authorized canary.signed_in canary.save_reload
 canary.registered_assistant canary.no_monetary_effect""",
 'F.human': 'human.ui_accepted human.product_accepted',
 'G.launch': 'human.public_launch_authorized'
}
def contract(context,refs):
    groups={g:s.split() for g,s in CHECKS.items()}
    atoms={i:dict(refs[i],predicate=i,version=1,stage=g)
           for g,ids in groups.items() for i in ids}
    return dict(context,project='SongwriterEngine',version=1,environment='fixture',
                objective='Readiness simulation v1',domain=DOMAIN,source=SOURCE,
                groups=groups,atoms=atoms,method='docs/copywriting-workflow.md',
                provider='test',money='none')

def evaluate_fixture(base,root,bundle,policy,pin,mission,rows,authority,now):
    try:
        valid=digest(contract(policy,policy['atoms']))==digest(policy)
    except (KeyError,TypeError,ValueError):
        valid=False
    if not valid:
        return dict(complete=False,commercially_ready=False,launch_authorized=False,production_verified=False,errors=['restore v1 readiness obligations'])
    result=bridge(base,root,bundle,policy,pin,mission,rows,authority,now)
    result['commercially_ready']=False
    result['simulation_only']=True
    result['method_improvement']='UNMEASURED'
    return result

def inventory():
    policy='customer policy only'
    pending='unfinished in sprint journal'
    local='source present, behavior unverified'
    facts=dict.fromkeys('checkout.test_mode checkout.server_price trial.five_days trial.no_repeat portal.customer_bound'.split(),policy)
    facts.update(dict.fromkeys('google.new_customer_provisioned webhook.signature_checked webhook.replay_safe promo.founder_allowed promo.other_denied renewal.entitlement_updated cancellation.access_revoked'.split(),pending))
    facts.update(dict.fromkeys('lyrics.protected_text_unchanged revision.saved_after_reload copy.method_discovered assistant.consent_checked'.split(),local))
    return {g:{k:dict(source=facts.get(k,'needs evidence'),state='UNVERIFIED')
               for k in ids.split()} for g,ids in CHECKS.items()}

if __name__=='__main__':
    import json
    print(json.dumps(dict(source=SOURCE,domain=DOMAIN,commercially_ready=False,
                          launch_authorized=False,inventory=inventory()),indent=2))


def evaluate_method(task,record,pin,critique,critique_pin,now,*,original=None):
    """Local evidence only. Supply independently retained pins, never payload assertions."""
    import subprocess
    from method_transfer import validate,check_critique,retained,LABEL,TASK
    ids=[k for k in CHECKS['B.staging'].split() if k.startswith('copy.')]
    result=dict(local={k:'UNVERIFIED' for k in ids},staging_verified=False,
                production_verified=False,human_accepted=False,launch_authorized=False,
                commercially_ready=False,authenticated_reviewer=False,improvement='UNMEASURED')
    try:
        if digest(record)!=pin or record['task']!=task or task not in (LABEL,TASK):
            raise ValueError('wrong scope or record')
        decision=check_critique(record,critique,critique_pin,now)
        result.update(model_decision=decision,review_pin=critique_pin)
        if task==LABEL:
            review,prior=retained(original,record,now)
            result.update(review=review,historical=prior)
            if not prior['complete']:
                result['error']='prior run expired or invalid, no renewed acceptance'
                return result
        else:
            review=validate(task,record,pin,now)
        result.update(review=review,scope='offline method only',receipt=pin)
        for k in ids:
            result['local'][k]='SATISFIED'
        if decision!='ACCEPT':
            result['local']['copy.application_verified']='UNVERIFIED'
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError,StopIteration,
            subprocess.SubprocessError) as exc:
        result['error']=str(exc)
    return result
