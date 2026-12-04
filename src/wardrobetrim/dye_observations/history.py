from bisect import bisect_left
from collections import defaultdict

from .contracts import Observation


class History:
    def __init__(self, snapshot, as_of):
        visible = defaultdict(list)
        self.future = set()
        self.as_of = as_of
        for details in snapshot.get('rows', {}).values():
            if max(details['sampled'], details['arrived']) > self.as_of:
                self.future.add(details['subject'])
            else:
                visible[details['subject']].append(Observation(**details))
        self.timeline = {}
        for subject, events in visible.items():
            events.sort(key=lambda item: (item.sampled, item.arrived, item.key))
            self.timeline[subject] = ([event.sampled for event in events], events)

    def past(self, subject, horizon):
        marks, events = self.timeline.get(subject, ((), ()))
        index = bisect_left(marks, horizon)
        return sorted(events[index:], key=lambda item: (-item.sampled, -item.arrived, item.key))

    def available(self, subject):
        return self.past(subject, 0)

    def missing_reason(self, subject):
        if subject in self.timeline:
            return 'SIGNAL_EXPIRED'
        return 'SIGNAL_NOT_YET_ARRIVED' if subject in self.future else 'SIGNAL_MISSING'
