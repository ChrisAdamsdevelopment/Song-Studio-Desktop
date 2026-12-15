"""Ephemeral public-key registry supplied out of band. No production mode."""
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from mission_gate import digest

def message(kind, body):
    return bytes.fromhex(digest(['offline-v1', kind, body]))

class Authority:
    def __init__(self, keys, qualifications):
        self.keys = dict(keys)
        self.qualified = frozenset(qualifications)
        raw = {key.public_bytes(Encoding.Raw,PublicFormat.Raw) for key in keys.values()}
        if len(raw)!=len(keys) or set(keys)!={'builder','observer','owner'}:
            raise ValueError('distinct fixture principals required')

    def valid(self, row, kind, role):
        try:
            if set(row)!={'body','signature'}:
                return False
            self.keys[role].verify(bytes.fromhex(row['signature']),message(kind,row['body']))
            return True
        except (InvalidSignature,ValueError,KeyError,TypeError):
            return False

    def evidence(self,row,predicate):
        b = row['body']
        role = 'owner' if predicate.startswith('human.') else 'observer'
        return (b['verifier']==role and b['version']==1 and
                (role,1,predicate) in self.qualified and self.valid(row,'evidence',role))

    def approved(self,row,scope,now):
        if not self.valid(row,'approval','owner'):
            return False
        b = row['body']
        return (isinstance(b,dict) and set(b)=={'scope','nonce','expires'}
                and b['scope']==digest(scope) and isinstance(b['nonce'],str)
                and bool(b['nonce'].strip()) and type(b['expires'])==int and now<b['expires']
                and scope['environment']=='fixture')
