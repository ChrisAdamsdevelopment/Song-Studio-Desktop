"""Offline cost accounting for creative operations; no billing or inference.

Rates are explicit commercial assumptions, never inferred from free endpoints.
Receipt usage is evidence of tokens, not evidence of a provider invoice.
"""
from decimal import Decimal, ROUND_CEILING
from dataclasses import dataclass

MILLION=Decimal(1000000)

def amount(value):
    if isinstance(value,bool):raise ValueError("Invalid monetary value")
    v=Decimal(str(value))
    if not v.is_finite() or v<0:raise ValueError("Invalid monetary value")
    return v

@dataclass(frozen=True)
class ModelRate:
    provider:str
    model:str
    input_per_million:Decimal
    output_per_million:Decimal
    source:str
    def __post_init__(self):
        if not all(isinstance(s,str) and s.strip() for s in (self.provider,self.model,self.source)):
            raise ValueError("Rate requires provenance and exact model")
        for k in ("input_per_million","output_per_million"):
            object.__setattr__(self,k,amount(getattr(self,k)))

def estimate_attempt(receipt,rates):
    """Unknown usage/model/rate remains unknown, including transport failures."""
    usage=receipt.get("usage")
    if not isinstance(usage,dict):return None
    i,o=usage.get("prompt_tokens"),usage.get("completion_tokens")
    if any(type(n) is not int or n<0 for n in (i,o)):return None
    if "total_tokens" in usage and usage["total_tokens"]!=i+o:return None
    key=(receipt.get("provider"),receipt.get("actual_model"))
    rate=rates.get(key)
    if not isinstance(rate,ModelRate) or (rate.provider,rate.model)!=key:return None
    return (i*rate.input_per_million+o*rate.output_per_million)/MILLION

def summarize_operations(operations,rates):
    """Caller supplies unique attempt IDs from durable server events.
    Includes failed attempts in numerator; counts useful completed results only.
    No prompts, lyrics or user identifiers are returned.
    """
    seen_ops,seen_attempts=set(),set()
    completed=unknown=attempts=0
    known=Decimal(0)
    for op in operations:
        oid=op["operation_id"]
        if not isinstance(oid,str) or not oid or oid in seen_ops:raise ValueError("Duplicate operation")
        seen_ops.add(oid)
        if type(op["delivered"]) is not bool:raise ValueError("Invalid outcome")
        completed+=op["delivered"]
        for attempt in op["attempts"]:
            aid=attempt["attempt_id"]
            if not isinstance(aid,str) or not aid or aid in seen_attempts:raise ValueError("Duplicate attempt")
            seen_attempts.add(aid);attempts+=1
            cost=estimate_attempt(attempt["receipt"],rates)
            if cost is None:unknown+=1
            else:known+=cost
    return {"operations":len(seen_ops),"completed":completed,"attempts":attempts,
            "unknown_attempts":unknown,"known_estimated_cost_usd":known,
            "estimated_cost_per_completed_usd":known/completed if completed and not unknown else None,
            "basis":"rate-based estimate; not invoiced spend"}

def package_budget(price_cents,credits,*,payment_rate="0.029",fixed_fee_cents=30,
                   billing_rate="0",non_inference_cents=0,target_margin="0.70"):
    """Conservative whole-cent fee rounding. Margin is on gross sales,
    not on net receipts. Non-inference allocation includes overhead,
    support, trial acquisition and refund allowance supplied by caller."""
    if any(type(n) is not int or n<0 for n in (price_cents,credits,fixed_fee_cents,non_inference_cents)) or not price_cents or not credits:
        raise ValueError("Invalid package")
    pr,br,m=map(amount,(payment_rate,billing_rate,target_margin))
    if pr+br>=1 or m>=1:raise ValueError("Invalid rates")
    fee=(Decimal(price_cents)*(pr+br)).to_integral_value(rounding=ROUND_CEILING)+fixed_fee_cents
    net=Decimal(price_cents)-fee
    budget=max(Decimal(0),Decimal(price_cents)*(1-m)-fee-non_inference_cents)
    return {"gross_usd":Decimal(price_cents)/100,"net_after_fees_usd":net/100,
            "net_per_credit_usd":net/100/credits,
            "inference_budget_per_credit_usd":budget/100/credits,
            "target_margin":m,"non_inference_allocation_usd":Decimal(non_inference_cents)/100}
