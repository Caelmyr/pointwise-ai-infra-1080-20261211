"""Run the offline cart receiving station."""
import argparse
import json
from pathlib import Path
import sys

from .counter import ACTIONS, Counter, bench, demo, fuzz, listener, parse
from .logbook import TrayLog


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='var/sortfolio.db')
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ACTIONS:
        request = commands.add_parser(action)
        request.add_argument('--input', type=Path)
    commands.add_parser('demo')
    service = commands.add_parser('serve')
    service.add_argument('--host', default='127.0.0.1')
    service.add_argument('--port', type=int, default=22230)
    load = commands.add_parser('bench')
    load.add_argument('--rows', type=int, default=247)
    load.add_argument('--repeat', type=int, default=5)
    trial = commands.add_parser('fuzz')
    trial.add_argument('--rounds', type=int, default=32)
    trial.add_argument('--seed', type=int, default=1574)
    options = parser.parse_args(argv)
    station = Counter(TrayLog(options.db))
    try:
        if options.action == 'serve':
            with listener(options.host, options.port, station) as process:
                try:
                    process.serve_forever(poll_interval=.1)
                except KeyboardInterrupt:
                    pass
            return
        if options.action == 'demo':
            result = demo(station)
        elif options.action == 'bench':
            result = bench(station, options.rows, options.repeat)
        elif options.action == 'fuzz':
            result = fuzz(station, options.rounds, options.seed)
        else:
            raw = options.input.read_text(encoding='utf-8') if options.input else sys.stdin.read()
            result = station.do(options.action, parse(raw))
        print(json.dumps(result, sort_keys=True))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.exit(2, f'sortfolio: {exc}\n')


if __name__ == '__main__':
    main()
