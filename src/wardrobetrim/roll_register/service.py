from ..storage import Fault, Projection, amend_rows
from .contracts import Card
from .postings import overlap, revise


def ensure_domain_values(stock):
    if not 2 <= stock['width_mm'] <= 600 or not 30 <= stock['needle_max'] <= 160:
        raise Fault('FABRIC_TOOLING_RANGE', '业务属性超出登记范围')


def authorize_change(card, old):
    ensure_domain_values(card['attrs'])
    item = card['attrs']
    if item['stock_cm'] < item['sealed_cm']:
        raise Fault('SEAL_EXCEEDS_ROLL', '留封长度超过实存长度')
    if old and old['attrs']['dye_lot'] != item['dye_lot']:
        raise Fault('LOT_IMMUTABLE', '重新染色须以新批号建账')


def collision(key, rows, previous):
    return None


def project_segments(future, before, tombstones, changed, declined):
    postings, detail = revise(before.get('postings', {}), before.get('rows', {}), future, changed)
    output = {'rows': future, 'retired': sorted(tombstones), 'postings': postings,
              'index_delta': detail.summary()}
    return Projection(output, tuple(changed), tuple(declined))


def amendments(current, operations, settings):
    history = current.get('rows', {})
    withdrawals = set(current.get('retired', ()))

    def parse_record(identifier, data, previous):
        document = Card.decode(identifier, data, settings['attributes']).as_entry()
        authorize_change(document, previous)
        return document

    proposed, ingested, failures = amend_rows(history, operations, parse_record, tombstones=withdrawals)
    changes = dict.fromkeys(ingested)
    handled = list(failures)
    for identifier in ingested:
        if diagnosis := collision(identifier, proposed, history):
            handled.append(dict(key=identifier, reason=diagnosis, message='同一段落或设备当前版本已有登记'))
            proposed.pop(identifier)
            changes.pop(identifier)
            if identifier in history:
                proposed[identifier] = history[identifier]
    newly_withdrawn = changes.keys() - proposed.keys()
    return project_segments(proposed, current, withdrawals | newly_withdrawn, changes, handled)


def restored(archived, present):
    dismissed = set(present['retired']).union(archived['retired'])
    recover = {identifier: entry for identifier, entry in archived['rows'].items() if identifier not in dismissed}
    modified = set(present['rows']).symmetric_difference(recover)
    for identifier in set(recover).intersection(present['rows']):
        if recover[identifier] != present['rows'][identifier]:
            modified.add(identifier)
    return project_segments(recover, present, dismissed, sorted(modified), ()).data
