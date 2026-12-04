from collections import Counter

from .contracts import Decision, Offer


def allocate(prospects, request, measures, settings, reader):
    rated, excluded = [], Counter()
    wanted = request.facets.get('length_cm', 20)
    ceiling = request.facets.get('max_delta', 250)
    for entry in prospects:
        lot = entry.card['attrs']
        measure = measures[entry.key]
        margin = lot['stock_cm'] - lot['sealed_cm'] - wanted
        if margin < 0 or measure.value > ceiling:
            excluded['DYE_DISTANCE' if margin >= 0 else 'ROLL_REMAINDER'] += 1
            continue
        color = 1 - measure.value / max(ceiling, 1)
        excess = min(margin, 600) / 600
        specificity = len(entry.lexical_matches) / max(1, len(request.terms))
        value = 0.60 * color + 0.16 * excess + 0.16 * specificity + entry.strength
        rated.append(Offer(entry, value, 'DYE_AND_STITCH', {
            'dye_lot': lot['dye_lot'], 'issue_cm': wanted, 'remaining_cm': margin, 'colour': measure.summary(),
        }))
    rated.sort(key=lambda option: (-option.value, option.detail['dye_lot'], option.candidate.key))
    return rated, excluded, 'PICKUP_LOTS' if rated else 'NO_USABLE_TRIM'


def pick_bundle(offers, layup, length, *, lot_limit=5):
    """Choose an issue lot for each cut while honoring shop-marked dye compatibility."""
    if layup < 1 or length < 1:
        return None
    best = None
    eligible = offers[:24]
    for first in eligible:
        a = first.detail
        first_lot = a['dye_lot']
        capacity = (a['remaining_cm'] + length) // length
        if capacity >= layup:
            trial = (0, -first.value, capacity - layup, (first.candidate.key,))
            split = [(first.candidate.key, layup)]
            if best is None or trial < best[0]:
                best = trial, split
            continue
        for second in eligible:
            if first is second or first_lot != second.detail['dye_lot']:
                continue
            take_first = min(capacity, layup - 1)
            take_second = layup - take_first
            remainder = (second.detail['remaining_cm'] + length) // length - take_second
            difference = abs(a['colour']['value'] - second.detail['colour']['value'])
            if remainder < 0 or difference > lot_limit:
                continue
            trial = (1, -(first.value + second.value) / 2, remainder, (first.candidate.key, second.candidate.key))
            if best is None or trial < best[0]:
                best = trial, [(first.candidate.key, take_first), (second.candidate.key, take_second)]
    if best is None:
        return None
    assert sum(cuts for _, cuts in best[1]) == layup
    return [{'stock': key, 'cuts': amount, 'issue_cm': length * amount} for key, amount in best[1]]


def batch_check(roll, offer):
    issue_cm = offer.detail['issue_cm']
    seam_cm = min(12, max(2, issue_cm // 15))
    required = issue_cm + seam_cm
    stock = roll['stock_cm'] - roll['sealed_cm']
    result = {'usable_width_mm': roll['width_mm'], 'needle_rating': roll['needle_max'],
              'trim_waste_cm': seam_cm, 'spare_allowance_cm': stock - required}
    if stock < required:
        return 'NOT_ENOUGH_TRIM_ALLOWANCE', result
    return None, result


def contract_check(options):
    dye_groups = {}
    for alternative in options:
        spec = alternative.detail
        if spec['issue_cm'] <= 0 or spec['remaining_cm'] < 0:
            return 'INVALID_ISSUE_TOTAL'
        load = dye_groups.setdefault(spec['dye_lot'], {'portion': spec['issue_cm'], 'supply': 0})
        if load['portion'] != spec['issue_cm']:
            return 'ALTERNATIVES_DISAGREE_ON_CUT'
        load['supply'] += spec['remaining_cm'] + spec['issue_cm']
    return None
