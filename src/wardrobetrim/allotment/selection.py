from collections import Counter

from ..storage import fingerprint
from .contracts import Decision, Offer


def requested_lengths(facets):
    """One exact length for every piece named by the repair order."""
    explicit = facets.get('lengths_cm')
    if explicit:
        return tuple(int(value) for value in explicit)
    count = int(facets.get('cuts', 2))
    length = int(facets.get('length_cm', 20))
    if count < 1 or length < 1:
        return ()
    return (length,) * count


def allocate(prospects, request, measures, settings, reader):
    rated, excluded = [], Counter()
    lengths = requested_lengths(request.facets)
    wanted = min(lengths) if lengths else request.facets.get('length_cm', 20)
    ceiling = request.facets.get('max_delta', 250)
    for entry in prospects:
        lot = entry.card['attrs']
        measure = measures[entry.key]
        margin = lot['stock_cm'] - lot['sealed_cm'] - wanted
        if margin < 0 or measure.value > ceiling:
            excluded['DYE_DISTANCE' if margin >= 0 else 'ROLL_REMAINDER'] += 1
            continue
        color = 1 - measure.value / max(ceiling, 1)
        # A partially used remnant should be finished before a fresh roll is
        # opened, so spare stock is no longer rewarded.
        remnant = 1 - min(margin, 600) / 600
        specificity = len(entry.lexical_matches) / max(1, len(request.terms))
        value = 0.60 * color + 0.16 * remnant + 0.16 * specificity + entry.strength
        rated.append(Offer(entry, value, 'DYE_AND_STITCH', {
            'dye_lot': lot['dye_lot'], 'issue_cm': wanted, 'remaining_cm': margin, 'colour': measure.summary(),
        }))
    rated.sort(key=lambda option: (-option.value, option.detail['dye_lot'], option.candidate.key))
    return rated, excluded, 'PICKUP_LOTS' if rated else 'NO_USABLE_TRIM'


def plan_identity(plan):
    return fingerprint(plan) if plan else ''


def _roll_table(offers):
    table = []
    for offer in offers:
        attrs = offer.candidate.card['attrs']
        capacity = attrs['stock_cm'] - attrs['sealed_cm']
        if capacity <= 0:
            continue
        colour = offer.detail.get('colour') or {}
        delta = colour.get('value')
        table.append({
            'offer': offer,
            'key': offer.candidate.key,
            'lot': attrs['dye_lot'],
            'capacity': capacity,
            'delta': int(delta) if isinstance(delta, int) else None,
            'value': offer.value,
        })
    return table


def _compatible(roll, lot, delta, lot_limit):
    # Rolls of the same dye lot may still differ; the shade spread is checked
    # on the finished plan instead of confining the group to one shade.
    if roll['lot'] != lot or roll['delta'] is None or delta is None:
        return False
    return True


def _anchored_groups(rolls, lot_limit):
    groups, seen = [], set()
    for anchor in rolls:
        if anchor['delta'] is None:
            continue
        members = [anchor] + [roll for roll in rolls
                              if roll is not anchor and _compatible(roll, anchor['lot'], anchor['delta'], lot_limit)]
        signature = tuple(sorted(roll['key'] for roll in members))
        if signature not in seen:
            seen.add(signature)
            groups.append(sorted(members, key=lambda roll: roll['key']))
    return groups


def _pack(group, lengths, mode):
    """Place every exact piece in one roll; no piece is spliced from offcuts."""
    remaining = {roll['key']: roll['capacity'] for roll in group}
    info = {roll['key']: roll for roll in group}
    order = sorted(remaining)
    sequence = sorted(enumerate(lengths), key=lambda item: (-item[1], item[0]))
    used_order, picks = [], {}

    for position, length in sequence:
        options = [key for key in order if remaining[key] >= length]
        if not options:
            return None
        spare = [key for key in used_order if remaining[key] >= length]
        if mode == 'remnant':
            chosen = min(options, key=lambda key: (remaining[key], -info[key]['value'], key))
        elif mode == 'compact':
            pool = spare or options
            chosen = min(pool, key=lambda key: (remaining[key], -info[key]['value'], key))
        elif mode == 'value':
            chosen = min(options, key=lambda key: (-info[key]['value'], remaining[key], key))
        elif mode == 'fresh':
            chosen = min(options, key=lambda key: (-remaining[key], -info[key]['value'], key))
        else:
            chosen = min(options, key=lambda key: (key,))
        remaining[chosen] -= length
        if chosen not in used_order:
            used_order.append(chosen)
        picks.setdefault(chosen, []).append((length, position))
    for key, pieces in picks.items():
        if sum(length for length, _ in pieces) > info[key]['capacity']:
            return None
    return tuple(sorted((key, tuple(sorted(pieces))) for key, pieces in picks.items()))


def _candidates(group, lengths):
    candidates, seen = [], set()
    for roll in group:
        if roll['capacity'] < sum(lengths):
            continue
        picks = ((roll['key'], tuple((length, position) for position, length in enumerate(lengths))),)
        if picks not in seen:
            seen.add(picks)
            candidates.append(picks)
    for mode in MODES:
        picks = _pack(group, lengths, mode)
        if picks is None or picks in seen:
            continue
        seen.add(picks)
        candidates.append(picks)
    return candidates


MODES = ('remnant', 'compact', 'value', 'fresh')


def _assignment(rolls, picks):
    entries = []
    for key, pieces in picks:
        ordered = sorted(pieces, key=lambda piece: piece[1])
        roll = rolls[key]
        entries.append((ordered[0][1], {
            'stock': key,
            'dye_lot': roll['lot'],
            'cuts': len(ordered),
            'issue_cm': sum(length for length, _ in ordered),
            'pieces': [length for length, _ in ordered],
        }))
    entries.sort(key=lambda item: item[0])
    return [entry for _, entry in entries]


def _verdict(rolls, picks, lot_limit):
    """Order plans: fewest rolls, best patches, then finish small remnants."""
    used = [key for key, pieces in picks if pieces]
    if not used:
        return None
    assigned = {key: sum(length for length, _ in pieces) for key, pieces in picks if pieces}
    if any(assigned[key] > rolls[key]['capacity'] for key in used):
        return None
    deltas = [rolls[key]['delta'] for key in used]
    if any(value is None for value in deltas):
        return None
    spread = max(deltas) - min(deltas)
    if spread > lot_limit:
        return None
    # Opening the fewest rolls keeps the patches alike. Among equally short
    # plans the better shade/offer quality wins; only then are remnants
    # finished first so a new roll is not opened while an old one sits idle.
    quality = sum(rolls[key]['value'] for key in used) / len(used)
    capacity_used = sum(rolls[key]['capacity'] for key in used)
    key = (len(used), -quality, spread, capacity_used, tuple(sorted(used)))
    return key


def pick_bundle(offers, plan=None, length=None, *, lot_limit=5):
    """Choose one roll for every exact piece, honoring capacity and shade spread."""
    if isinstance(plan, int):
        lengths = (int(length),) * plan if length and plan >= 1 else ()
    elif plan is None:
        lengths = ()
    else:
        lengths = tuple(int(value) for value in plan)
    if not lengths or any(value < 1 for value in lengths):
        return None
    rolls = _roll_table(offers)
    if not rolls:
        return None
    total = sum(lengths)
    if total > sum(roll['capacity'] for roll in rolls):
        return None
    best = None
    groups = _anchored_groups(rolls, lot_limit)
    for group in groups:
        if total > sum(roll['capacity'] for roll in group):
            continue
        table = {roll['key']: roll for roll in group}
        candidates = _candidates(group, lengths)
        for picks in candidates:
            verdict = _verdict(table, picks, lot_limit)
            if verdict is None:
                continue
            if best is None or verdict < best[0]:
                best = verdict, table, picks
    if best is None:
        return None
    _, table, picks = best
    return _assignment(table, picks)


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
