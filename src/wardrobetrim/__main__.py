from argparse import ArgumentParser
from pathlib import Path
import json
import os
import sys
from tempfile import TemporaryDirectory

from .desk import SearchDesk
from .server import serve
from .settings import default_sample, disturbance_sample, read
from .storage import Fault
from .conservation_gate.contracts import Reader


COMMAND = 'find-trim'
MUTATIONS = ('stage', 'publish', 'cancel', 'rollback')


def exercise(variant):
    content = read(default_sample())
    changed = read(disturbance_sample())
    subject = Reader.decode(content['reader'])
    moment = changed['clock']
    with TemporaryDirectory(prefix='wardrobetrim-') as folder:
        path = Path(folder) / 'exercise.db'
        start = SearchDesk(path, clock=lambda: moment)
        start.seed()
        original = start.query(content['query'], subject)
        if not variant:
            return original
        journal = []
        for step in changed['steps']:
            journal.append(start.apply(step['action'], step['payload']))
        end = SearchDesk(path, clock=lambda: moment)
        latest = end.query(changed['query'], subject)
        state = 'CURRENT'
        try:
            end.receipt(original['id'], subject)
        except Fault as issue:
            state = issue.reason
        return dict(before=original, changes=journal, after_reopen=latest, previous_receipt=state)


def credentials(form):
    if form.reader is not None:
        data = read(form.reader)
    elif form.use_sample_reader:
        data = read(default_sample())['reader']
    else:
        return Reader()
    return Reader.decode(data)


def cli():
    root = ArgumentParser(prog='wardrobetrim', description='戏服修补辅料检索')
    root.add_argument('--db', default=os.getenv('SERVICE_DB', 'state/register.sqlite3'))
    menus = root.add_subparsers(dest='operation', metavar='操作', required=True)
    registry = menus.add_parser('seed', help='写入一套起始登记')
    registry.add_argument('--file')
    registry.set_defaults(invoke=lambda desk, options: desk.seed(options.file))
    demo = menus.add_parser('demo', help='运行本地业务记录')
    demo.add_argument('--dirty', action='store_true')
    demo.set_defaults(invoke=lambda desk, options: exercise(options.dirty))
    for operation, hint in ((COMMAND, '符合针法与入库规格的可领辅料批'), ('receipt', '重读当前结果')):
        task = menus.add_parser(operation, help=hint)
        task.add_argument('--reader', type=Path)
        task.add_argument('--use-sample-reader', action='store_true')
        if operation == COMMAND:
            task.add_argument('--file', required=True)
            task.set_defaults(invoke=lambda desk, options: desk.query(read(options.file), credentials(options)))
        else:
            task.add_argument('identifier')
            task.set_defaults(invoke=lambda desk, options: desk.receipt(options.identifier, credentials(options)))
    history = menus.add_parser('editions', help='查询版次')
    history.add_argument('--channel')
    history.set_defaults(invoke=lambda desk, options: desk.editions(options.channel))
    for kind in MUTATIONS:
        operation = menus.add_parser(kind)
        operation.add_argument('--file', required=True)
        operation.set_defaults(invoke=lambda desk, options: desk.apply(options.operation, read(options.file)))
    http = menus.add_parser('serve', help='启动本地 JSON 服务')
    http.add_argument('--host', default='127.0.0.1')
    http.add_argument('--port', default=8000, type=int)
    http.add_argument('--seed', action='store_true')
    http.set_defaults(invoke=run_http)
    return root


def run_http(desk, form):
    if form.seed:
        desk.seed()
    serve(desk, form.host, form.port)


def main():
    form = cli().parse_args()
    try:
        desk = None if form.operation == 'demo' else SearchDesk(form.db)
        if (result := form.invoke(desk, form)) is not None:
            json.dump(result, sys.stdout, ensure_ascii=False, indent=2, allow_nan=False)
            print()
    except Fault as error:
        text = json.dumps(dict(error=error.reason, message=str(error)), ensure_ascii=False)
        print(text, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
