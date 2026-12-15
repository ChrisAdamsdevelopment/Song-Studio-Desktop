"""Single project database. No transport. Treat dispatch table as an outbox."""
import json
from mission_gate import digest

def setup(ledger, db, cap):
    ledger.init(db,cap)
    with ledger.tx(db) as c:
        c.execute("""CREATE TABLE intents(op TEXT PRIMARY KEY REFERENCES dispatch(op),
                   nonce TEXT UNIQUE NOT NULL, request TEXT NOT NULL, revision INTEGER NOT NULL)""")

def reserve(ledger, db, request, approval, authority, clock):
    op, units = request['attempt'], request['units']
    if (request['action']!='simulate' or request['money']!='none'
            or request['provider'] not in ('test','live','offline')
            or request['kind'] not in ('read','keyed','unsafe')
            or not isinstance(op,str) or not op or type(units)!=int or units<=0):
        raise ValueError('unauthorized operation')
    fp=digest(request)
    with ledger.tx(db) as c:
        if not authority.approved(approval,request,clock()):
            raise ValueError('approval')
        old=c.execute('SELECT * FROM dispatch WHERE op=?',(op,)).fetchone()
        if old:
            if old['fp']!=fp:
                raise ValueError('attempt conflict')
            return old['state']
        if c.execute("SELECT 1 FROM dispatch WHERE state IN ('unknown','in_flight')").fetchone():
            raise ValueError('reconcile first')
        cap=c.execute('SELECT cap FROM budget').fetchone()[0]
        if units+c.execute('SELECT COALESCE(sum(reserved),0) FROM dispatch').fetchone()[0]>cap:
            raise ValueError('budget')
        c.execute("INSERT INTO dispatch VALUES(?,?,?,?,'reserved',NULL,NULL)",
                  (op,fp,request['kind'],units))
        c.execute('INSERT INTO intents VALUES(?,?,?,0)',
                  (op,approval['body']['nonce'],json.dumps(request)))
        ledger.event(c,op,'reserved',{'scope':fp})
        return 'reserved'

def advance(ledger,db,op,revision,target,authority,receipt=None):
    with ledger.tx(db) as c:
        row=ledger.get(c,op)
        intent=c.execute('SELECT * FROM intents WHERE op=?',(op,)).fetchone()
        if revision!=intent['revision']:
            raise ValueError('stale revision')
        state=row['state']
        if target=='in_flight' and (state=='reserved' or
                                    state=='unknown' and row['model']=='read'):
            if c.execute("SELECT 1 FROM dispatch WHERE op!=? AND state IN ('unknown','in_flight')",
                         (op,)).fetchone():
                raise ValueError('unresolved')
        elif target=='unknown' and state=='in_flight':
            pass
        elif state in ('in_flight','unknown') and target in ('success','rejected'):
            expected=dict(attempt=op,scope=row['fp'],revision=revision,outcome=target)
            if (not authority.valid(receipt,'reconcile','observer')
                    or receipt['body']!=expected):
                raise ValueError('independent receipt required')
        else:
            raise ValueError('unsafe transition')
        c.execute('UPDATE intents SET revision=revision+1 WHERE op=?',(op,))
        c.execute('UPDATE dispatch SET state=?,receipt=? WHERE op=?',
                  (target,json.dumps(receipt),op))
        ledger.event(c,op,target,{'revision':revision+1,'receipt':receipt})
