"""Command-line entry point. Load settings before importing the application."""
import os
from pathlib import Path


def configure():
    """Load only documented settings. Never evaluate shell commands in .env."""
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--sandbox', action='store_true', help='Require a polling tenant')
    parser.add_argument('--eval', action='store_true', help='Enable evaluation routes')
    args = parser.parse_args()
    allowed = {'HOST','PORT','DB','OPS_TOKEN','TMS_API_KEY','ENABLE_EVAL','REMINDER_SECONDS','MESSAGE_INR'}
    path = Path('.env')
    if path.is_file():
        for n, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            name, sep, value = line.partition('=')
            if not sep or name.strip() not in allowed:
                raise SystemExit(f'Invalid .env line {n}. See .env.example')
            if value.strip():
                os.environ.setdefault(name.strip(),value.strip())
    if args.sandbox and not os.getenv('TMS_API_KEY'):
        key = Path('.private/key')
        if not key.is_file() or not key.read_text().strip():
            raise SystemExit('Set TMS_API_KEY first')
        os.environ['TMS_API_KEY'] = key.read_text().strip()
    if args.eval:
        os.environ['ENABLE_EVAL'] = '1'


if __name__ == "__main__":
    configure()
    from rescue.api import serve
    serve()
