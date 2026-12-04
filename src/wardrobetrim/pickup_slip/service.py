from dataclasses import dataclass, field
import json

from ..allotment.selection import pick_bundle, plan_identity, requested_lengths
from ..storage import Fault, fingerprint
from .audit import (outcome_marker, owner_hash, previous, readback as _readback, retry as _retry,
                    verify_content, window_digest)
from .contracts import Binding, request_key


@dataclass
class Slip:
    identity: str
    input: object
    handled: dict
    live: Binding
    evidence: dict = field(default_factory=dict)

    def materialize(self, registry, result, output):
        return {**output, 'id': self.identity, 'query': self.input.summary(),
                'editions': Binding.for_editions(registry).summary(), 'decision': self.handled,
                'version_record': versions(registry, self.live), 'live_binding': self.live.digest(),
                'evidence': self.evidence, 'trim_lots': result}


def phase_statistics(gates, discovery, reading, settings):
    passage = {'retrieval': discovery.stats()}
    if settings.get('confidential'):
        return dict(passage, availability='VISIBLE_SCOPE_ONLY')
    passage['admission'] = gates.totals()
    values = {}
    for measure in reading.values():
        name = (measure[0] if isinstance(measure, tuple) else measure).source
        values[name] = values.get(name, 0) + 1
    passage['observation_sources'] = values
    return passage


def payload(key, demand, phases, live, gates, retrieved, measures, decision, settings):
    items, view = present(decision, demand, settings)
    view['roll_audit'] = document_details(items, demand, settings)
    result = decision.summary()
    if settings['confidential'] and len(items) == 0:
        result.update(reason='INSUFFICIENT_EVIDENCE', omitted={})
    summary = phase_statistics(gates, retrieved, measures, settings)
    return Slip(key, demand, result, live, summary).materialize(phases, items, view)


def persist(ledger, identifier, raw, actor, active, body, receipt_at):
    check = outcome_marker(body)
    body['trace'] = dict(form='trim_lots', issued_at=receipt_at, result_digest=check)
    plan = plan_identity(body['pickup']['cut_plan']) if body.get('pickup') else ''
    ledger.put_receipt(identifier, owner_hash(actor), fingerprint(raw), active.digest(), body, receipt_at,
                       plan=plan, window=window_digest(active), request_body=raw)
    return body


def readback(ledger, name, reader, active, recompute=None):
    return _readback(ledger, name, reader, active, recompute)


def retry(ledger, identifier, raw, reader, binding, recompute=None):
    return _retry(ledger, identifier, raw, reader, binding, recompute)


def versions(editions, stamp):
    from .audit import versions as render
    return render(editions, stamp)


def present(decision, demand, settings):
    stock = [offer.summary() for offer in decision.offers]
    lengths = requested_lengths(demand.facets)
    plan = pick_bundle(decision.offers, lengths) if lengths else None
    return stock, {'pickup': {
        'offered_lots': len(stock),
        'cut_plan': plan,
        'cut_lengths_cm': list(lengths),
        'alternatives_share_unit': 'cm',
        'requested_cm': sum(lengths) if lengths else 0,
    }}


def document_details(result, request, settings):
    entries = []
    for row in result:
        fields = row.get('detail', row)
        branch = {
            'dye_lot': fields.get('dye_lot'),
            'issue_cm': fields.get('issue_cm'),
            'remaining_cm': fields.get('remaining_cm'),
            'operation': row.get('key', row.get('source_id', row.get('id'))),
        }
        entries.append(branch)
    return {
        'region': request.region,
        'requested_length_cm': request.facets.get('length_cm'),
        'requested_lengths_cm': list(requested_lengths(request.facets)),
        'valid_bounds': [request.start, request.stop],
        'issues': entries,
    }
