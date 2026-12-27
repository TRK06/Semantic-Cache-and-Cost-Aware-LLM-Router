#!/usr/bin/env python3
"""Generate an API key for a tenant and print the API_KEYS entry to configure.

Only the SHA-256 digest goes into server configuration; hand the plaintext key to the client once
and store it in a secret manager. Never commit either value to the repository.
"""
import argparse, json, re, secrets, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.security import hash_api_key

def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tenant',help='tenant the key is bound to, e.g. acme')
    args=parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}',args.tenant):
        parser.error('tenant must match [A-Za-z0-9][A-Za-z0-9_-]{0,127}')
    key='scr_'+secrets.token_urlsafe(32)
    print(f'API key for tenant {args.tenant!r} (shown once; give it to the client):\n  {key}\n')
    print('Add this entry to API_KEYS in the server environment (merge with existing entries):')
    print('  API_KEYS='+json.dumps({hash_api_key(key):args.tenant}))

if __name__=='__main__': main()
