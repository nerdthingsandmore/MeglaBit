#!/usr/bin/env python3
"""Read the public release snapshot. No keys, wallet operations or downloads."""
import json
import re
import sys
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError

ENDPOINT='https://meglabit.org/api/v1/release.json'
USER_AGENT='MeglaBit-SDK-preview/1.0 (+https://meglabit.org/developers)'
MAX_BYTES=65536


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_release(opener=None):
    request=Request(ENDPOINT,headers={'User-Agent':USER_AGENT,'Accept':'application/json'})
    client=opener if opener is not None else build_opener(NoRedirect)
    with client.open(request,timeout=10) as response:
        if response.status!=200 or response.headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json':
            raise ValueError('Expected a successful JSON response')
        raw=response.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError('Release snapshot exceeds the size limit')
    data=json.loads(raw)
    if (not isinstance(data,dict) or data.get('schema')!='meglabit-public-release-v1'
            or data.get('phase')!='local-regtest-preview'):
        raise ValueError('Unknown release snapshot contract')
    commit=data.get('source',{}).get('commit','')
    if not isinstance(commit,str) or not re.fullmatch('[0-9a-f]{40}',commit):
        raise ValueError('Invalid source identity')
    flags=data.get('availability')
    if (not isinstance(flags,dict) or set(flags)!={'local_regtest','connected_public_testnet',
            'public_mining','mainnet','public_binaries','stable_language_sdk'}
            or any(type(value) is not bool for value in flags.values())):
        raise ValueError('Availability flags are missing or ambiguous')
    return data


def main():
    try:
        release=fetch_release()
    except (HTTPError,URLError,OSError,ValueError,TypeError,AttributeError):
        print('Cannot read the release snapshot. Check connectivity, HTTP status and API version. '
              'No credentials are required.',file=sys.stderr)
        return 1
    print(json.dumps({key:release[key] for key in ('schema','as_of','phase','source','availability')},indent=2))
    return 0


if __name__=='__main__':
    sys.exit(main())
