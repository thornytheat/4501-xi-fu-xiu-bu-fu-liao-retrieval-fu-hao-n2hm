from dataclasses import asdict, dataclass

from ..storage import Fault, integer, record, string


@dataclass(frozen=True, slots=True)
class Observation:
    key: str
    subject: str
    schema: str
    sampled: int
    arrived: int
    values: dict

    @classmethod
    def decode(cls, key, source, previous, schemas):
        schema = string(source.get('schema'), 'schema', 40)
        if schema not in schemas:
            raise Fault('UNKNOWN_SIGNAL_SCHEMA', '未登记的观测版式')
        sampled = integer(source.get('sampled'), 'sampled')
        arrived = integer(source.get('arrived'), 'arrived')
        if sampled > arrived:
            raise Fault('ARRIVAL_ORDER', '观测到达时间早于采样时间')
        subject = string(source.get('subject'), 'subject', 72)
        supplied = record(source.get('values'))
        columns = schemas[schema]
        if supplied.keys() != columns.keys():
            raise Fault('SIGNAL_FIELDS', '观测字段与声明的版式不匹配')
        values = unpack(schema, supplied, columns)
        row = cls(key, subject, schema, sampled, arrived, values)
        if previous is not None and previous != asdict(row):
            raise Fault('SIGNAL_IMMUTABLE', '观测编号已绑定其他数据，请以新编号补报')
        return row


@dataclass(frozen=True, slots=True)
class Measure:
    value: int
    source: str
    reason: str
    key: str | None = None
    sampled: int | None = None

    def summary(self):
        return asdict(self)


def unpack(schema, supplied, columns):
    if schema == 'shade.v1':
        return {
            'delta_e_centi': integer(supplied['delta_e_centi'], 'delta_e_centi', *columns['delta_e_centi']),
            'swatches': integer(supplied['swatches'], 'swatches', *columns['swatches']),
        }
    raise Fault('UNKNOWN_SIGNAL_SCHEMA', '未找到此观测版式的输入程序')
