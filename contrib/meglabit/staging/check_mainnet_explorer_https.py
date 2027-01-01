"""Rehearse loopback HTTPS at mainnet genesis plus a separate large synthetic index."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_explorer_https import Source, compare, fingerprint, proxy, replacement
from check_portal_load import AMOUNT, DEST, cases, fixture, serving, workload
from history import MAINNET, REGTEST, address_for
from mainnet_portal import observation_file


def check_actual_genesis(index, observation, folder):
    state=observation_file(observation)
    assert (state.height,state.tip)==(0,MAINNET.genesis)
    before=fingerprint(index)
    with serving(index,lambda:observation_file(observation),network=MAINNET) as server:
        with proxy(folder,server.server_port) as client:
            page=client.fetch('/')
            assert b'MeglaBit mainnet' in page
            tip=client.fetch('/v1/tip')
            assert tip['network']==MAINNET.prefix and tip['ready'] and tip['height']==0
            block=client.fetch('/v1/blocks/0')
            assert block['hash']==MAINNET.genesis and len(block['items'])==1
            transaction=client.fetch('/v1/transactions/'+block['items'][0])
            assert transaction['total_atomic']=='0' and transaction['outputs']['items'][0]['data']
            assert client.fetch('/v1/tip',405,method='POST')=={'error':'read only'}
            assert client.fetch('/history.sqlite',404)=={'error':'unknown route'}
    assert fingerprint(index)==before


def check_synthetic(folder):
    db, rebuilt=folder/'history.sqlite',folder/'rebuilt.sqlite'
    fixture(db,network=MAINNET)
    baseline=fingerprint(db)
    source=Source(MAINNET)
    address='/v1/addresses/'+quote(address_for(DEST,MAINNET),safe='')
    foreign='/v1/addresses/'+quote(address_for(DEST,REGTEST),safe='')
    with ExitStack() as backend:
        server=backend.enter_context(serving(db,source.observe,network=MAINNET))
        port=server.server_port
        with proxy(folder,port) as client:
            client.fetch(foreign,400)
            client.fetch('/v1/blocks?limit=51',400)
            client.fetch('/v1/tip',400,headers={'Host':'wrong.invalid'})
            results=workload(client.fetch,source.update,server,network=MAINNET)
            assert fingerprint(db)==baseline
            replacement(db,source,client.fetch)
            replaced=fingerprint(db)
            assert replaced!=baseline
            backend.close()
            for route,_ in cases(MAINNET):
                assert client.fetch(route,503)=={'error':'explorer unavailable'}
            backend.enter_context(serving(db,source.observe,port=port,network=MAINNET))
            assert client.fetch('/readyz')['ready']
            assert client.fetch(address)['balance_atomic']==str(899*(AMOUNT-5500))
            fixture(rebuilt,replaced=True,network=MAINNET)
            compared=compare(db,rebuilt,source,client.fetch)
            assert fingerprint(db)==replaced
    return dict(results,blocks=1001,transactions=50501,synthetic=True,https=True,
                index_bytes=db.stat().st_size,load_did_not_change_index=True,
                actual_genesis_https_verified=True,untrusted_certificate_refused=True,
                replacement_recovery_verified=True,rebuilt_routes_compared=compared,
                backend_restart=True,outage_503=8)


if __name__=='__main__':
    assert os.geteuid()!=0 and socket.if_nameindex()==[(1,'lo')]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--genesis-index',type=Path,required=True)
    parser.add_argument('--genesis-observation',type=Path,required=True)
    args=parser.parse_args()
    os.umask(0o077)
    with TemporaryDirectory() as temp:
        root=Path(temp)
        actual=root/'actual'
        synthetic=root/'synthetic'
        actual.mkdir()
        synthetic.mkdir()
        check_actual_genesis(args.genesis_index,args.genesis_observation,actual)
        print('PASS: verified HTTPS at the real genesis, no write or database download.',flush=True)
        print(json.dumps(check_synthetic(synthetic),sort_keys=True),flush=True)
