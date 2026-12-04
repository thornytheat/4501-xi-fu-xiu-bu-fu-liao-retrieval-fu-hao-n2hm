from collections import namedtuple
from datetime import datetime, timezone

from .operations import Operations
from .settings import configuration, default_sample, read
from .storage import CHANNELS, Database, Fault, integer, record, string
from .conservation_gate.contracts import Reader
from .conservation_gate.service import live_window, restrict
from .allotment.service import decide
from .atelier_terms.service import prepare
from .pickup_slip import service as receipts
from .weave_lookup.service import shortlist
from .dye_observations.service import derive

Job = namedtuple('Job', 'raw identifier server_time data_time reader predecessor')


def editions_at(ledger, seconds):
    result = {}
    for stream in CHANNELS:
        active = ledger.edition(stream, at=seconds)
        if not active:
            raise Fault('NO_ACTIVE_EDITION', '业务初始化或生效时间有缺项', 409)
        result[stream] = active
    return result


class SearchDesk:
    def __init__(self, db_path, clock=None):
        self.config = configuration()
        self.secured = self.config['confidential']
        self.repository = Database(db_path)
        self.manager = Operations(self.config)
        self.observe_clock = clock or self.server_clock

    @staticmethod
    def server_clock():
        return int(datetime.now(timezone.utc).timestamp())

    def seed(self, file=None):
        supplied = read(file or default_sample())
        with self.repository.transaction(write=True) as quest:
            return self.manager.seed(quest, supplied)

    def apply(self, action, body):
        with self.repository.transaction(write=True) as quest:
            return self.manager.apply(quest, action, body)

    def editions(self, channel=None):
        if channel is None:
            names = CHANNELS
        elif channel in CHANNELS:
            names = (channel,)
        else:
            raise Fault('UNKNOWN_CHANNEL', '无此业务登记册', 404)
        with self.repository.transaction(read=True) as quest:
            info = {}
            for name in names:
                info[name] = quest.chronology(name)
            return info

    def job(self, payload, owner):
        fields = record(payload)
        observed = self.observe_clock()
        given = integer(fields.get('at', observed), 'at')
        if given > observed:
            raise Fault('FUTURE_QUERY', '请求发生时间超前')
        previous = fields.get('prior')
        if previous is not None and not self.secured:
            raise Fault('UNSUPPORTED_CONTEXT', '当前接口没有对话引用')
        when = observed if self.secured else given
        return Job(fields, receipts.request_key(fields), observed, when, owner,
                   None if previous is None else string(previous, 'prior', 90))

    def binding(self, versions, second, reader):
        access = ''
        if self.secured:
            book = versions['catalog'].data
            rules = versions['policy'].data
            access = live_window(book['rows'], rules, reader, second)
        return receipts.Binding.for_editions(versions, window=access)

    def query(self, body, reader=Reader()):
        job = self.job(body, reader)
        with self.repository.transaction(write=True) as state:
            actual = editions_at(state, job.server_time)
            verified = self.binding(actual, job.server_time, reader)
            retry = receipts.retry(state, job.identifier, job.raw, job.reader, verified,
                                   lambda raw: self.plan_for(state, raw, job.reader))
            if retry is not None:
                return retry
            result = self.calculate(state, job, actual, verified)
            return receipts.persist(state, job.identifier, job.raw, reader, verified, result, job.server_time)

    def calculate(self, state, job, actual, verified):
        versions = editions_at(state, job.data_time)
        versions['policy'] = actual['policy']
        previous, context_status = receipts.previous(state, job.predecessor, job.reader, verified)
        source = dict(job.raw, at=job.data_time)
        request = prepare(source, clock=job.server_time, dictionary=versions['dictionary'].data, settings=self.config,
                          prior=previous, prior_status=context_status)
        current = versions['catalog'].data
        protected = set(actual['catalog'].data['retired'])
        safe = {number: entry for number, entry in current['rows'].items() if number not in protected}
        access = restrict(safe, actual['policy'].data, request, job.reader, job.server_time, confidential=self.secured)
        recalled = shortlist(current, access.valid, request, self.config)
        learned = derive(recalled.ordered, versions['signals'].data, request, self.config)
        selected = decide(recalled, request, learned, self.config, job.reader)
        return receipts.payload(job.identifier, request, versions, verified, access, recalled, learned, selected, self.config)

    def plan_for(self, state, raw, reader):
        """Re-rank the same repair order against the registers now in force."""
        fields = record(raw)
        observed = self.observe_clock()
        job = Job(fields, receipts.request_key(fields), observed, observed, reader,
                  fields.get('prior') if isinstance(fields.get('prior'), str) else None)
        actual = editions_at(state, observed)
        checked = self.binding(actual, observed, reader)
        result = self.calculate(state, job, actual, checked)
        return (result.get('pickup') or {}).get('cut_plan')

    def receipt(self, identifier, reader=Reader()):
        timestamp = self.observe_clock()
        with self.repository.transaction(read=True) as state:
            known = editions_at(state, timestamp)
            validity = self.binding(known, timestamp, reader)
            return receipts.readback(state, identifier, reader, validity,
                                     lambda raw: self.plan_for(state, raw, reader))
