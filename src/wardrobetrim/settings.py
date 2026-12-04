import json
from pathlib import Path

from .storage import Fault, record


HOME_DIR = Path(__file__).resolve().parents[2]
QUERY_ROUTE = '/api/find-trim'
CHANNELS_USED = ('catalog', 'dictionary', 'policy', 'signals')


def read(path):
    try:
        return record(json.loads(Path(path).read_text(encoding='utf-8')))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise Fault('SOURCE_UNREADABLE', f'读取 JSON 失败：{Path(path).name}') from error


def configuration():
    return read(HOME_DIR / 'configs' / 'operations.json')


def default_sample():
    return HOME_DIR / 'sample_data' / 'roll_register.json'


def disturbance_sample():
    return HOME_DIR / 'sample_data' / 'conservation_gate_updates.json'
