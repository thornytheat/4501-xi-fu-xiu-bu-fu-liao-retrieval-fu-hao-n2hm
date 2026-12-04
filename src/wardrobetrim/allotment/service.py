from .contracts import Decision, Offer
from .selection import batch_check, contract_check, allocate, pick_bundle


def corroboration(offer):
    routes = dict(offer.candidate.ranks)
    inventory = offer.candidate.card['attrs']
    score = offer.candidate.strength
    frame = {
        'primary_lane': routes.get('weave'),
        'confirming_lane': routes.get('swatch'),
        'stock_cm': inventory['stock_cm'],
        'width_mm': inventory['width_mm'],
        'needle_max': inventory['needle_max'],
        'retrieval_weight': round(score, 8),
    }
    return frame


def decide(recalled, demand, measures, settings, reader):
    prospects = recalled.ordered
    if not prospects:
        return Decision((), {}, recalled.reason)
    choice = allocate(prospects, demand, measures, settings, reader)
    options, omitted, reason = choice
    failures = dict(omitted)
    verified = []
    for offer in options:
        issue, controls = batch_check(offer.candidate.card['attrs'], offer)
        if issue is not None:
            failures[issue] = failures.get(issue, 0) + 1
            continue
        detail = {**offer.detail, 'controls': controls, 'corroboration': corroboration(offer), 'placement': allocation_rank(offer, len(verified) + 1)}
        verified.append(Offer(offer.candidate, offer.value, offer.reason, detail))
        if len(verified) >= demand.limit:
            break
    if options and not verified:
        reason = 'NO_VERIFIED_RESULT'
    if issue := contract_check(verified):
        return Decision((), {**failures, issue: 1}, 'INCONSISTENT_ISSUE_PLAN')
    return Decision(tuple(verified), failures, reason)


def allocation_rank(option, next_position):
    detail = option.detail
    attribute = detail.get('issue_cm')
    constraint = detail.get('remaining_cm')
    authority = detail.get('dye_lot')
    marker = {'original_position': next_position, 'accepted_unit': authority}
    marker['issue_cm'] = attribute
    if constraint is not None:
        marker['remaining_cm'] = constraint
    if authority is None:
        marker['authority_status'] = 'MISSING_AUTHORITY'
    else:
        marker['authority_status'] = 'DECLARED'
    return marker
