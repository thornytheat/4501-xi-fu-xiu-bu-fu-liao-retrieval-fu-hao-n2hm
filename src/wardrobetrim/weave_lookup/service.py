from ..textscan import tokens
from .contracts import Candidate, Retrieval
from .matching import fuse, lexical, matched_ratio, reached_by


def domain_lanes(valid, demand, text):
    requested = demand.facets.get('stitch')
    fiber = demand.facets.get('material')
    lot, finish = {}, {}
    for key, entry in valid.items():
        attrs = entry['attrs']
        if requested and requested in attrs['stitches']:
            lot[key] = (attrs['stock_cm'] - attrs['sealed_cm']) / 1000 + (3 if fiber and fiber == attrs['fiber'] else 0)
        if key in text:
            surface = tokens(' '.join(entry['aliases']))
            ratio = matched_ratio(surface, demand.terms)
            if ratio:
                finish[key] = ratio
    return {'weave': lot, 'swatch': finish}


def shortlist(snapshot, records, request, settings):
    if not records:
        return Retrieval((), {}, 'NO_ELIGIBLE_ENTRY')
    match, titles = lexical(request.terms, snapshot['postings'], records)
    by_feature = corroborate(request, records, domain_lanes(records, request, match))
    lanes = {**by_feature, 'register': match}
    blended = fuse(lanes, constant=settings.get('rank_constant', 14), channel_weight={'register': 1.0, **settings['channels']})
    if not blended:
        return Retrieval((), reached_by(lanes), 'NO_MATCHING_TERM')
    slots = []
    for record_id, weight, origin in blended:
        if len(slots) == settings.get('recall_budget', 90):
            break
        hit_terms = titles.get(record_id, ())
        slots.append(Candidate(record_id, origin, hit_terms, weight, records[record_id]))
    return Retrieval(tuple(slots), reached_by(lanes), 'RECALLED')

def corroborate(request, board, proposed):
    primary_route = proposed.get('swatch', {})
    compatible_route = proposed.get('weave', {})
    label = request.facets.get('material')
    method = request.facets.get('stitch')
    if label is None and method is None:
        return proposed
    evidence = batch_evidence(request, board, primary_route, compatible_route)
    selected = {}
    for lane, scores in proposed.items():
        adjusted = {}
        for identifier, point in scores.items():
            datum = evidence[identifier]
            penalty = datum['conflicting'] * 0.30
            excess = datum['alignment'] * 0.18
            if point > 0:
                adjusted[identifier] = point * (1.0 + excess - penalty)
        selected[lane] = adjusted
    return selected


def batch_evidence(request, approved, primary, compatibility):
    ideal = request.facets.get('material')
    variant = request.facets.get('stitch')
    wanted = set(request.terms)
    evaluated = {}
    for key, offer in approved.items():
        profile = offer['attrs']
        common = len(wanted.intersection(tokens(profile['dye_lot'])))
        expected = ideal is not None and profile['fiber'] != ideal
        selector = variant is not None and variant not in profile['stitches']
        agreement = ((key in primary) + (key in compatibility)) / 2
        room = max(0, profile['stock_cm']) / (1 + max(0, profile['stock_cm']) + profile['sealed_cm'])
        evaluated[key] = dict(alignment=agreement + min(common, 4) / 4 + room / 4,
                              conflicting=expected + selector)
    return evaluated
