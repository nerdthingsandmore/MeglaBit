"""Check both shutdown directions of the private TCP relay with local test data."""
import socket
import subprocess
import time
import unittest


class RelayTest(unittest.TestCase):
    def exchange(self, close_peer):
        with socket.socket() as server:
            server.bind(('127.0.0.1', 0))
            server.listen()
            server.settimeout(4)
            addr = f'TCP4:127.0.0.1:{server.getsockname()[1]},connect-timeout=5'
            client, bridge = socket.socketpair()
            with client, bridge:
                client.settimeout(4)
                with subprocess.Popen(['/usr/bin/socat', '-t1', '-T300', 'STDIO', addr],
                                      stdin=bridge, stdout=bridge) as proc:
                    bridge.close()
                    try:
                        with server.accept()[0] as peer:
                            peer.settimeout(4)
                            client.sendall(b'ping')
                            self.assertEqual(peer.recv(4, socket.MSG_WAITALL), b'ping')
                            peer.sendall(b'pong')
                            self.assertEqual(client.recv(4, socket.MSG_WAITALL), b'pong')
                            start = time.monotonic()
                            if close_peer:
                                peer.close()
                            else:
                                client.close()
                            self.assertEqual(proc.wait(timeout=3), 0)
                            self.assertEqual((client if close_peer else peer).recv(1), b'')
                            print('Peer' if close_peer else 'Client', 'EOF, relay exited in',
                                  round(time.monotonic() - start, 3), 'seconds', flush=True)
                    finally:
                        if proc.poll() is None:
                            proc.kill()

    def test_peer_eof(self):
        self.exchange(close_peer=True)

    def test_client_eof(self):
        self.exchange(close_peer=False)


if __name__ == '__main__':
    unittest.main()
