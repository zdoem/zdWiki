"""Generate/rotate personal tokens without printing credentials; stdlib only."""
import argparse
import hashlib
import json
import os
import re
import secrets
from pathlib import Path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', type=Path, default=Path('deploy/secrets'))
    parser.add_argument('--name', required=True)
    parser.add_argument('--role', choices=['read', 'write', 'admin'], default='read')
    parser.add_argument('--kind', choices=['agent', 'human'], default='agent')
    parser.add_argument('--rotate', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_.-]{1,100}', args.name) or args.name in ('.', '..'):
        parser.error('Invalid token name')
    # The server needs the hashes, not the private .token files (mode 0600).
    args.directory.mkdir(parents=True, exist_ok=True, mode=0o755)
    file = args.directory / 'tokens.json'
    records = json.loads(file.read_text(encoding='utf-8')) if file.exists() else {'tokens': []}
    if any(r['id'] == args.name for r in records['tokens']) and not args.rotate:
        parser.error('Identity exists; use --rotate')
    token = secrets.token_urlsafe(48)
    record = dict(id=args.name, role=args.role, kind=args.kind, sha256=hashlib.sha256(token.encode()).hexdigest())
    records['tokens'] = [r for r in records['tokens'] if r['id'] != args.name] + [record]
    token_file = args.directory / (args.name + '.token')
    for target, value in [(token_file, token+'\n'), (file, json.dumps(records, indent=2)+'\n')]:
        temp = target.with_suffix(target.suffix+'.tmp')
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as handle:
            handle.write(value)
        os.replace(temp, target)
        if target == file:
            target.chmod(0o644)
    print(f'Token saved to {token_file}; server hashes saved to {file}. Keep the .token file private.')

if __name__ == '__main__':
    main()
