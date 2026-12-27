"""Offline rules extracted from task7/task7_conflicts.py (HW1)."""
import itertools,json

VERSION='task7-1.0.0'

def js(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def resolve(rows,mode='scalar',value_kind='text',observation=False):
    """Return final state/value plus a decision for every original assertion.

    Authority is field-specific reviewed metadata, never guessed from a domain.
    Capture time and source count cannot outweigh substantive evidence.
    """
    decisions={r['assertion_id']:('rejected' if r['quality']=='invalid' else 'pending',r['quality_reason']) for r in rows}
    eligible=[r for r in rows if r['quality']=='eligible']
    if not eligible:return ('pending' if any(r['quality']=='pending' for r in rows) else 'missing'),None,decisions,'no_eligible_assertion'
    values={js(r['value']) for r in eligible}
    status='observed' if observation else 'verified'
    if mode=='set':
        for r in eligible:decisions[r['assertion_id']]=('selected','supported_member_union')
        return status,[json.loads(v) for v in sorted(values)],decisions,'supported_member_union'
    if len(values)==1:
        for r in eligible:decisions[r['assertion_id']]=('selected','consistent_eligible_sources')
        return status,eligible[0]['value'],decisions,'consistent_eligible_sources'
    # Narrower date precision is useful only if every date is compatible.
    if value_kind=='date':
        dates=[r['value'] for r in eligible]
        compatible=all(a==b or a.startswith(b+'-') or b.startswith(a+'-') for a,b in itertools.combinations(dates,2))
        if compatible:
            precise=max(dates,key=len)
            winners=[r for r in eligible if r['value']==precise and all(r['authority']>=s['authority'] and r['match_confidence']>=s['match_confidence'] for s in eligible)]
            if winners:
                for r in eligible:decisions[r['assertion_id']]=('selected' if r['value']==precise else 'supporting','compatible_precision_refinement')
                return status,precise,decisions,'compatible_precision_refinement'
    # A unique value can dominate only with stronger reviewed authority and no
    # weaker identity match than every contradicting candidate.
    winners=[]
    for value in sorted(values):
        same=[r for r in eligible if js(r['value'])==value]
        other=[r for r in eligible if js(r['value'])!=value]
        if any(all(r['authority']>s['authority'] and r['match_confidence']>=s['match_confidence'] for s in other) for r in same):
            winners.append(value)
    if len(winners)==1:
        chosen=winners[0]
        for r in eligible:decisions[r['assertion_id']]=('selected' if js(r['value'])==chosen else 'rejected','authority_and_match_dominance')
        return status,json.loads(chosen),decisions,'authority_and_match_dominance'
    for r in eligible:decisions[r['assertion_id']]=('pending','unresolved_competing_values')
    return 'conflict',None,decisions,'unresolved_competing_values'
