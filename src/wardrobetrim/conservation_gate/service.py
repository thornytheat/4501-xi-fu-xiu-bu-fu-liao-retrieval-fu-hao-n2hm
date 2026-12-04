from ..storage import Projection, amend_rows, fingerprint
from .eligibility import AccessMatrix, GateResult, encode


def shortest_piece(facets):
    explicit = facets.get('lengths_cm')
    if explicit:
        return min(int(value) for value in explicit)
    return int(facets.get('length_cm', 0))


def domain_limit(item, card, request):
    required = request.facets.get('stitch')
    if required and required not in item['stitches']:
        return 'STITCH_MISMATCH'
    shortest = shortest_piece(request.facets)
    if item['stock_cm'] - item['sealed_cm'] < shortest:
        return 'ROLL_REMAINDER'
    allowed = request.facets.get('material')
    if allowed and item['fiber'] != allowed:
        return 'FIBER_MISMATCH'
    return specialist_review(item, card, request)


def specialist_review(roll, card, request):
    filters = request.facets
    if filters.get('single_roll') and roll['stock_cm'] - roll['sealed_cm'] < filters['single_roll']:
        return 'SEAMLESS_CUT_ONLY'
    if filters.get('needle_grade') and roll['needle_max'] < filters['needle_grade']:
        return 'NEEDLE_GRADE'
    floor = filters.get('min_width_mm')
    if floor is not None and roll['width_mm'] < floor:
        return 'ROLL_WIDTH'
    return None


def amendments(active, change_set):
    live_book = active.get('rows', {})
    mapped, allowed, issues = amend_rows(live_book, change_set, encode)
    return Projection(dict(rows=mapped), allowed, issues)


def live_window(rows, policy, reader, clock):
    matrix = AccessMatrix(policy.get('rows', {}), reader, clock)
    return fingerprint(matrix.stamp(rows))


def reason_for(card, matrix, request, confidential):
    present = matrix.as_of
    if scoped := matrix.visible_now(card):
        return scoped
    if confidential and not card['starts'] <= present < card['ends']:
        return 'DOCUMENT_EXPIRED'
    if card['starts'] >= request.stop or card['ends'] <= request.start:
        return 'OUTSIDE_WINDOW'
    if request.region and request.region != card['region']:
        return 'REGION'
    if embargo := matrix.blocked(card, request.start, request.stop):
        return embargo
    return domain_limit(card['attrs'], card, request)


def restrict(rows, register, demand, reader, clock, *, confidential=False):
    matrix = AccessMatrix(register.get('rows', {}), reader, clock)
    excluded, visible = {}, {}
    for key, document in rows.items():
        problem = reason_for(document, matrix, demand, confidential)
        if not problem:
            visible[key] = document
            continue
        excluded[key] = problem
    return GateResult(visible, excluded, restriction_summary(demand, excluded))


def restriction_summary(request, verdict):
    facets = ('single_roll', 'needle_grade', 'min_width_mm',)
    active = {item: request.facets[item] for item in facets if item in request.facets}
    return {'additional_filters': active,
            'evaluated': sum(1 for reason in verdict.values() if reason not in ('AUDIENCE','SCOPE'))}
