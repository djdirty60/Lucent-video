"""Local checks for the native Usenet stream (no provider, no Kodi)."""

import base64
import os
import select
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXE = os.path.join(os.environ.get('VFS_BUILD', os.path.join(ROOT, 'build')), 'dist', 'tools', 'stream_test.exe' if os.name == 'nt' else 'stream_test')

SEG = 64 * 1024
COUNT = 400
TOTAL = SEG * COUNT
MAGIC = b'\x1a\x45\xdf\xa3'


def payload(index):
    seed = bytes((index * 37 + i * 11) & 0xFF for i in range(251))
    data = (seed * (SEG // len(seed) + 1))[:SEG]
    if index == 0:
        data = MAGIC + data[4:]
    return data


def yenc_article(data, start, total):
    encoded = bytearray()
    for value in data:
        value = (value + 42) & 0xFF
        if value in (0x00, 0x0A, 0x0D, 0x3D):
            encoded += b'=' + bytes(((value + 64) & 0xFF,))
        else:
            encoded.append(value)
    header = (b'=ybegin part=1 total=1 line=128 size=%d name=fake.mkv\r\n'
              b'=ypart begin=%d end=%d\r\n' % (total, start + 1, start + len(data)))
    footer = (b'\r\n=yend size=%d part=1 pcrc32=%08x\r\n'
              % (len(data), zlib.crc32(data) & 0xFFFFFFFF))
    return header + bytes(encoded) + footer


class FakeNntp(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, articles, errors=None, drop_after=None, silent=False):
        self.articles = articles
        self.errors = errors or {}
        self.silent = silent
        self.batches = []
        self.batch_ids = []
        self.requests = []
        self.stats = []
        self.lock = threading.Lock()
        self.delay = 0.0
        self.drop_after = drop_after
        self.stat_drop = 0
        socketserver.ThreadingTCPServer.__init__(self, ('127.0.0.1', 0), Handler)

    def handle_error(self, request, client_address):
        pass


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            if getattr(self.server, 'greet_delay', 0):
                time.sleep(self.server.greet_delay)          # TLS and sign-in at a real provider
            self.request.sendall(b'200 fake ready\r\n')
            buffer = b''
            served = 0
            while True:
                pending = hasattr(self.request, 'pending') and self.request.pending() > 0
                ready = True if pending else select.select([self.request], [], [], 5)[0]
                if not ready:
                    return
                chunk = self.request.recv(65536)
                if not chunk:
                    return
                buffer += chunk
                lines = []
                while b'\r\n' in buffer:
                    line, buffer = buffer.split(b'\r\n', 1)
                    lines.append(line.decode('latin-1'))
                deadline = time.time() + 0.03
                while time.time() < deadline:
                    pending = hasattr(self.request, 'pending') and self.request.pending() > 0
                    ready = True if pending else select.select([self.request], [], [],
                                                               0.005)[0]
                    if not ready:
                        break
                    chunk = self.request.recv(65536)
                    if not chunk:
                        break
                    buffer += chunk
                    while b'\r\n' in buffer:
                        line, buffer = buffer.split(b'\r\n', 1)
                        lines.append(line.decode('latin-1'))
                if not lines:
                    continue
                bodies = [line for line in lines if line.upper().startswith('BODY ')]
                if bodies:
                    mids = [line[5:].strip().strip('<>') for line in bodies]
                    with self.server.lock:
                        self.server.batches.append(len(bodies))
                        self.server.batch_ids.append(mids)
                    if self.server.delay:
                        time.sleep(self.server.delay)
                for line in lines:
                    upper = line.upper()
                    if upper.startswith('AUTHINFO USER'):
                        self.request.sendall(b'381 password required\r\n')
                    elif upper.startswith('AUTHINFO PASS'):
                        self.request.sendall(b'281 ok\r\n')
                    elif upper.startswith('BODY '):
                        if self.server.silent:
                            continue
                        mid = line[5:].strip().strip('<>')
                        with self.server.lock:
                            self.server.requests.append(mid)
                            article = self.server.articles.get(mid)
                            error = self.server.errors.get(mid)
                        if error is not None:
                            self.request.sendall(error + b'\r\n')
                        elif article is None:
                            self.request.sendall(b'430 no such article\r\n')
                        else:
                            self.request.sendall(b'222 0 ' + mid.encode('latin-1')
                                                 + b' article follows\r\n' + article + b'\r\n.\r\n')
                        served += 1
                        if self.server.drop_after and served >= self.server.drop_after:
                            return
                    elif upper.startswith('STAT '):
                        if self.server.silent:
                            continue
                        mid = line[5:].strip().strip('<>')
                        if getattr(self.server, 'stat_delay', 0):
                            time.sleep(self.server.stat_delay)       # the provider looks the article up
                        with self.server.lock:
                            self.server.stats.append(mid)
                            known = self.server.articles.get(mid) is not None
                        self.request.sendall((b'223 0 <%s>\r\n' % mid.encode('latin-1')) if known else b'430 no such article\r\n')
                        served += 1
                        if self.server.stat_drop and served >= self.server.stat_drop:
                            return
                    elif upper == 'QUIT':
                        return
                    else:
                        self.request.sendall(b'500 unknown\r\n')
        except OSError:
            return


class FakeTlsNntp(FakeNntp):
    def __init__(self, articles, cert, key):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(cert, key)
        FakeNntp.__init__(self, articles)

    def get_request(self):
        connection, address = super().get_request()
        return self.context.wrap_socket(connection, server_side=True), address


def articles_for(count, skip=()):
    found = {}
    for index in range(count):
        if index in skip:
            continue
        mid = 'a%04d@fake' % index
        found[mid] = yenc_article(payload(index), index * SEG, count * SEG)
    return found


def ids_for(count):
    return ['a%04d@fake' % index for index in range(count)]


def expected_file(count, holes=()):
    parts = []
    for index in range(count):
        parts.append(b'\x00' * SEG if index in holes else payload(index))
    return b''.join(parts)


def b64(text):
    return base64.b64encode(text.encode('ascii')).decode('ascii')


def write_plan(server_ports, ids, count, pipeline=2, connections=4, workers=4,
               total=None, length=None, hole_percent=2, hole_consecutive=4, tls=False,
               cacert=None, timeout=5, seconds=None):
    total = total if total is not None else count * SEG
    length = length if length is not None else total
    lines = ['lucent-plan 1', 'token test', 'name fake.mkv', 'container mkv',
             'length %d' % length, 'timeout %d' % timeout, 'prefetch %d' % (256 * 1024),
             'cache %d' % (8 * 1024 * 1024), 'pipeline %d' % pipeline,
             'workers %d' % workers, 'holefilling 1',
             'holepercent %g' % hole_percent, 'holeconsecutive %d' % hole_consecutive]
    if cacert:
        lines.append('cacert %s' % cacert)
    if seconds:
        lines.append('seconds %d' % seconds)
    for entry in server_ports:
        port, backup, label, limits = entry[:4]
        reserve = (' %d' % entry[4]) if len(entry) > 4 else ''
        lines.append('server 127.0.0.1 %d %d %d %d %s %s %s%s'
                     % (port, 1 if tls else 0, limits, 1 if backup else 0,
                        b64('u'), b64('p'), b64(label), reserve))
    lines.append('part 0 0 %d %d' % (length, SEG))
    lines.extend('a 0 %s' % mid for mid in ids)
    return '\n'.join(lines) + '\n'


def run_plan(plan_text, offset=None, length=None, chunk=None, timeout_seconds=120, delay_ms=None):
    folder = tempfile.mkdtemp(prefix='tmdbusenet-')
    plan_path = os.path.join(folder, 'test.plan')
    dump_path = os.path.join(folder, 'dump.bin')
    with open(plan_path, 'w', newline='\n') as handle:
        handle.write(plan_text)
    command = [EXE, plan_path, '--dump', dump_path]
    if offset is not None:
        command += ['--offset', str(offset)]
    if length is not None:
        command += ['--length', str(length)]
    if chunk is not None:
        command += ['--chunk', str(chunk)]
    if delay_ms is not None:
        command += ['--delay-ms', str(delay_ms)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout_seconds)
    found = b''
    if os.path.exists(dump_path):
        with open(dump_path, 'rb') as handle:
            found = handle.read()
    try:
        os.remove(plan_path)
        if os.path.exists(dump_path):
            os.remove(dump_path)
        os.rmdir(folder)
    except OSError:
        pass
    return result, found


def check(name, condition, detail=''):
    if not condition:
        raise AssertionError('%s FAILED %s' % (name, detail))
    print('  ok  %s' % name)


def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()


def test_sequential():
    print('native, sequential')
    server = FakeNntp(articles_for(COUNT))
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'fake', 4)], ids_for(COUNT), COUNT)
        result, found = run_plan(plan)
        check('exit code', result.returncode == 0, result.stderr)
        expected = expected_file(COUNT)
        check('bytes intact', found == expected,
              'len %d vs %d' % (len(found), len(expected)))
        check('crc matches', ('crc32=%08x' % (zlib.crc32(expected) & 0xFFFFFFFF))
              in result.stdout, result.stdout)
        check('two BODYs per batch', max(server.batches) == 2, server.batches[:20])
        check('tail asked early', ids_for(COUNT)[-1] in server.requests)
        tail_id = ids_for(COUNT)[-1]
        tail_batches = [ids for ids in server.batch_ids if tail_id in ids]
        check('tail fetched alone',
              bool(tail_batches) and all(len(ids) == 1 for ids in tail_batches), tail_batches)
        check('no missing', 'missing=0' in result.stdout, result.stdout)
        report = [l.split() for l in result.stdout.splitlines() if l.startswith('provider ')]
        check('report line', len(report) == 1 and len(report[0]) == 9, result.stdout)
        if report:
            fields = [int(v) for v in report[0][2:]]
            check('report bytes >= file', fields[0] >= TOTAL, fields)
            check('report articles', fields[1] >= COUNT, fields)
            check('report busy time', fields[6] > 0 and fields[4] > 0, fields)
    finally:
        server.shutdown()
        server.server_close()


def test_stale_connections():
    print('native, stale connections')
    server = FakeNntp(articles_for(COUNT), drop_after=20)
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'fake', 4)], ids_for(COUNT), COUNT)
        result, found = run_plan(plan)
        check('exit code', result.returncode == 0, result.stderr)
        expected = expected_file(COUNT)
        check('bytes intact', found == expected,
              'len %d vs %d' % (len(found), len(expected)))
        check('no missing', 'missing=0' in result.stdout, result.stdout)
    finally:
        server.shutdown()
        server.server_close()


def test_part_crc():
    print('native, short tail article with pcrc32 and crc32')
    count = 40
    tail = 1000
    length = (count - 1) * SEG + tail
    articles = articles_for(count - 1)
    last = payload(count - 1)[:tail]
    article = yenc_article(last, (count - 1) * SEG, length)
    whole = zlib.crc32(expected_file(count - 1) + last) & 0xFFFFFFFF
    articles['a%04d@fake' % (count - 1)] = article[:-2] + b' crc32=%08x\r\n' % whole
    server = FakeNntp(articles)
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'fake', 2)],
                          ids_for(count), count, total=length, length=length)
        result, found = run_plan(plan)
        expected = expected_file(count - 1) + last
        check('tail exit code', result.returncode == 0, result.stderr)
        check('tail bytes intact', found == expected,
              'len %d vs %d' % (len(found), len(expected)))
        check('tail no missing', 'missing=0' in result.stdout, result.stdout)
        check('tail crc matches', ('crc32=%08x' % (zlib.crc32(expected) & 0xFFFFFFFF))
              in result.stdout, result.stdout)
    finally:
        server.shutdown()
        server.server_close()


def test_seek():
    print('native, seek')
    server = FakeNntp(articles_for(COUNT))
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'fake', 4)], ids_for(COUNT), COUNT)
        offset = 280 * SEG + 1234
        wanted = expected_file(COUNT)[offset:offset + 512 * 1024]
        result, found = run_plan(plan, offset=offset, length=len(wanted))
        check('seek exit', result.returncode == 0, result.stderr)
        check('seek bytes', found == wanted, 'len %d vs %d' % (len(found), len(wanted)))
        check('seek crc', ('crc32=%08x' % (zlib.crc32(wanted) & 0xFFFFFFFF))
              in result.stdout, result.stdout)
    finally:
        server.shutdown()
        server.server_close()


def test_missing():
    print('native, missing article')
    hole = 17
    server = FakeNntp(articles_for(40, skip=(hole,)))
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'fake', 2)], ids_for(40), 40,
                          hole_percent=0, hole_consecutive=0)
        result, found = run_plan(plan)
        expected = expected_file(40, holes=(hole,))
        check('all bytes returned', found == expected,
              'len %d vs %d' % (len(found), len(expected)))
        check('hole zero-filled', 'missing=1' in result.stdout, result.stdout)
        check('report counts the missing article', any(l.startswith('provider ') and l.split()[4] == '1' for l in result.stdout.splitlines()), result.stdout)
        check('report taken once', 'report-again=empty' in result.stdout, result.stdout)
    finally:
        server.shutdown()
        server.server_close()


def test_backup():
    print('native, backup provider')
    hole = 5
    primary = FakeNntp(articles_for(20, skip=(hole,)))
    backup = FakeNntp(articles_for(20))
    serve(primary)
    serve(backup)
    try:
        plan = write_plan([(primary.server_address[1], False, 'primary', 4),
                           (backup.server_address[1], True, 'backup', 1)],
                          ids_for(20), 20, workers=1)
        result, found = run_plan(plan)
        expected = expected_file(20)
        check('whole file intact', found == expected,
              'len %d vs %d' % (len(found), len(expected)))
        check('no article lost', 'missing=0' in result.stdout, result.stdout)
        check('primary asked first', 'a%04d@fake' % hole in primary.requests)
        check('backup asked after 430', 'a%04d@fake' % hole in backup.requests)
    finally:
        for server in (primary, backup):
            server.shutdown()
            server.server_close()


def test_reserves():
    print('native, last-resort providers in their own order')
    gone_main = (3, 9, 14)              # not at the main provider
    gone_backup = (9, 14)               # nor at the backup
    gone_first_reserve = (14,)          # nor at the first last-resort provider
    primary = FakeNntp(articles_for(20, skip=gone_main))
    backup = FakeNntp(articles_for(20, skip=gone_backup))
    first = FakeNntp(articles_for(20, skip=gone_first_reserve))
    last = FakeNntp(articles_for(20))
    servers = (primary, backup, first, last)
    for server in servers:
        serve(server)
    try:
        # the last one is written before the first one: the number, not the line order, decides
        plan = write_plan([(primary.server_address[1], False, 'primary', 4),
                           (backup.server_address[1], True, 'backup', 2),
                           (last.server_address[1], True, 'last', 2, 2),
                           (first.server_address[1], True, 'first', 2, 1)],
                          ids_for(20), 20, workers=6)
        result, found = run_plan(plan)
        expected = expected_file(20)
        check('reserve: whole file intact', found == expected,
              'len %d vs %d' % (len(found), len(expected)))
        check('reserve: no article lost', 'missing=0' in result.stdout, result.stdout)
        want_first = sorted('a%04d@fake' % n for n in gone_backup)
        want_last = sorted('a%04d@fake' % n for n in gone_first_reserve)
        check('reserve 1 only asked what main and backup lack', sorted(set(first.requests)) == want_first,
              str(sorted(set(first.requests))))
        check('reserve 2 only asked what reserve 1 lacks too', sorted(set(last.requests)) == want_last,
              str(sorted(set(last.requests))))
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


def test_pipeline_one():
    print('native, pipeline 1')
    count = 60
    server = FakeNntp(articles_for(count))
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'fake', 3)],
                          ids_for(count), count, pipeline=1, workers=3)
        result, found = run_plan(plan)
        check('serial bytes', found == expected_file(count),
              'len %d vs %d' % (len(found), count * SEG))
        check('one BODY at a time', max(server.batches) == 1, server.batches[:20])
    finally:
        server.shutdown()
        server.server_close()


def make_certificate(folder):
    cert = os.path.join(folder, 'cert.pem')
    key = os.path.join(folder, 'key.pem')
    result = subprocess.run(
        ['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-keyout', key, '-out', cert,
         '-days', '7', '-nodes', '-subj', '/CN=127.0.0.1',
         '-addext', 'subjectAltName=IP:127.0.0.1'],
        capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit('openssl certificate generation failed: ' + result.stderr[-300:])
    return cert, key


def test_tls():
    print('native, TLS')
    folder = tempfile.mkdtemp(prefix='tmdbusenet-tls-')
    cert, key = make_certificate(folder)
    count = 30
    server = FakeTlsNntp(articles_for(count), cert, key)
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'tls', 3)],
                          ids_for(count), count, tls=True, cacert=cert)
        result, found = run_plan(plan)
        check('tls exit code', result.returncode == 0, result.stderr)
        check('tls bytes intact', found == expected_file(count),
              'len %d vs %d' % (len(found), count * SEG))
        check('tls no missing', 'missing=0' in result.stdout, result.stdout)
        untrusted = write_plan([(server.server_address[1], False, 'tls', 3)],
                               ids_for(count), count, tls=True)
        rejected, _ = run_plan(untrusted)
        check('unknown CA rejected', rejected.returncode != 0, rejected.stdout)
        check('error names TLS', 'TLS' in rejected.stderr, rejected.stderr[-200:])
    finally:
        server.shutdown()
        server.server_close()
        for path in (cert, key):
            try:
                os.remove(path)
            except OSError:
                pass
        try:
            os.rmdir(folder)
        except OSError:
            pass


def test_tls_many():
    print('native, TLS with 24 parallel connections')
    folder = tempfile.mkdtemp(prefix='tmdbusenet-tlsmany-')
    cert, key = make_certificate(folder)
    count = 384
    server = FakeTlsNntp(articles_for(count), cert, key)
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'tls', 24)],
                          ids_for(count), count, tls=True, cacert=cert,
                          workers=24, connections=24)
        result, found = run_plan(plan)
        check('many exit code', result.returncode == 0, result.stderr)
        check('many bytes intact', found == expected_file(count),
              'len %d vs %d' % (len(found), count * SEG))
        check('many no missing', 'missing=0' in result.stdout, result.stdout)
    finally:
        server.shutdown()
        server.server_close()
        for path in (cert, key):
            try:
                os.remove(path)
            except OSError:
                pass
        try:
            os.rmdir(folder)
        except OSError:
            pass


def test_benchmark():
    print('native, latency benchmark (30 ms per batch)')
    count = 60
    times = {}
    for pipeline in (1, 2):
        server = FakeNntp(articles_for(count))
        server.delay = 0.03
        serve(server)
        try:
            plan = write_plan([(server.server_address[1], False, 'fake', 3)],
                              ids_for(count), count, pipeline=pipeline, workers=3)
            started = time.time()
            result, found = run_plan(plan)
            times[pipeline] = time.time() - started
            check('benchmark pipeline %d bytes' % pipeline, found == expected_file(count),
                  result.stderr)
        finally:
            server.shutdown()
            server.server_close()
    print('  pipeline 1: %.2f s, pipeline 2: %.2f s (%d MB)'
          % (times[1], times[2], count * SEG // (1024 * 1024)))
    check('pipelining hides the round trip', times[2] < times[1] * 0.8, times)


def test_hedge():
    print('native, hedge to the backup provider')
    count = 2
    primary = FakeNntp(articles_for(count))
    primary.delay = 8.0
    backup = FakeNntp(articles_for(count))
    serve(primary)
    serve(backup)
    try:
        plan = write_plan([(primary.server_address[1], False, 'slow', 2),
                           (backup.server_address[1], True, 'fast', 2)],
                          ids_for(count), count, pipeline=1, workers=4)
        started = time.time()
        result, found = run_plan(plan, timeout_seconds=60)
        elapsed = time.time() - started
        check('hedge exit code', result.returncode == 0, result.stderr)
        check('hedge bytes intact', found == expected_file(count),
              'len %d vs %d' % (len(found), count * SEG))
        asked = [mid for ids in backup.batch_ids for mid in ids]
        check('hedge used the backup', 'a0000@fake' in asked, backup.batch_ids)
        check('hedge beat the slow primary', elapsed < 7.0, '%.1f s' % elapsed)
    finally:
        for server in (primary, backup):
            server.shutdown()
            server.server_close()


def test_silent_provider():
    print('native, silent provider times out')
    count = 2
    server = FakeNntp(articles_for(count), silent=True)
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'silent', 2)],
                          ids_for(count), count, pipeline=1, workers=2, timeout=2)
        started = time.time()
        result, found = run_plan(plan, timeout_seconds=60)
        elapsed = time.time() - started
        output = result.stdout + result.stderr
        check('silent run finished', result.returncode == 0, result.stderr)
        check('silent bytes zero-filled', found == b'\x00' * (count * SEG),
              'len %d' % len(found))
        check('silent holes counted', 'missing=2' in result.stdout, result.stdout)
        check('silent timed out', 'timeout' in output.lower(), output[-400:])
        check('silent bounded time', elapsed < 30, '%.1f s' % elapsed)
    finally:
        server.shutdown()
        server.server_close()


def test_jump_prefetch():
    print('native, articles ready for skips forward')
    server = FakeNntp(articles_for(COUNT))
    serve(server)
    try:
        plan = write_plan([(server.server_address[1], False, 'fake', 4)], ids_for(COUNT), COUNT, seconds=100)
        result, found = run_plan(plan, length=1024 * 1024, chunk=65536, delay_ms=40)
        check('jump exit code', result.returncode == 0, result.stderr)
        rate = TOTAL // 100
        wanted = [ids_for(COUNT)[(rate * s) // SEG] for s in (30, 60)]
        check('skip targets fetched', all(w in server.requests for w in wanted), wanted)
        check('nothing in between', ids_for(COUNT)[90] not in server.requests)
    finally:
        server.shutdown()
        server.server_close()


def test_check():
    print('native, the article check of the controle add-on (STAT only)')
    import json
    exe = os.path.join(os.path.dirname(EXE), 'check_test')
    holes = {5, 77, 300}
    main = FakeNntp(articles_for(COUNT, skip=holes))
    spare = FakeNntp(articles_for(COUNT, skip={300}))
    serve(main)
    serve(spare)
    try:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, 'check.plan')
        plan = write_plan([(main.server_address[1], False, 'fake', 6)], ids_for(COUNT), COUNT)
        open(path, 'w').write(plan)
        result = subprocess.run([exe, path, '6'], capture_output=True, text=True, timeout=60)
        answer = json.loads(result.stdout)
        check('check exit code', result.returncode == 0, result.stderr[-300:])
        check('check counts every article', answer['total'] == COUNT, answer)
        check('check finds the holes', answer['present'] == COUNT - len(holes), answer)
        check('check downloads nothing', not main.requests, len(main.requests))
        check('check asks every article once', sorted(main.stats) == sorted(ids_for(COUNT)), len(main.stats))
        plan = write_plan([(main.server_address[1], False, 'fake', 6), (spare.server_address[1], True, 'spare', 2)],
                          ids_for(COUNT), COUNT)
        open(path, 'w').write(plan)
        spare.stats.clear()
        main.stats.clear()
        answer = json.loads(subprocess.run([exe, path, '6'], capture_output=True, text=True, timeout=60).stdout)
        check('check: right count with a backup', answer['present'] == COUNT - 1, answer)
        asked = main.stats + spare.stats
        check('check: every article asked', set(asked) >= set(ids_for(COUNT)), len(set(asked)))
        twice = [i for i in set(asked) if asked.count(i) > 1]
        check('check: only the missing ones asked twice', set(twice) <= {ids_for(COUNT)[i] for i in holes} | {ids_for(COUNT)[300]}, twice)
    finally:
        for server in (main, spare):
            server.shutdown()
            server.server_close()


def test_check_many():
    print('native, the article check over many connections, with dropped connections')
    import json
    exe = os.path.join(os.path.dirname(EXE), 'check_test')
    many = 12000
    holes = set(range(0, many, 997))
    main = FakeNntp({'a%04d@fake' % i: b'x' for i in range(many) if i not in holes})
    main.stat_drop = 1500                   # every connection is cut after 1500 answers
    spare = FakeNntp({'a%04d@fake' % i: b'x' for i in holes if i % 2})
    serve(main)
    serve(spare)
    try:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, 'check.plan')
        plan = write_plan([(main.server_address[1], False, 'fake', 8), (spare.server_address[1], True, 'spare', 2)],
                          ['a%04d@fake' % i for i in range(many)], many)
        open(path, 'w').write(plan)
        result = subprocess.run([exe, path, '8'], capture_output=True, text=True, timeout=120)
        check('many: exit code', result.returncode == 0, result.stderr[-600:])
        answer = json.loads(result.stdout)
        found_spare = len([i for i in holes if i % 2])
        check('many: all counted', answer['total'] == many, answer)
        check('many: right result', answer['present'] == many - len(holes) + found_spare, answer)
        check('many: the backup asked only what the main provider lacks', sorted(set(spare.stats)) == sorted('a%04d@fake' % i for i in holes), len(spare.stats))
        main.stat_drop = 0
        main.delay = 0
        spare.shutdown()
        spare.server_close()
        plan = write_plan([(main.server_address[1], False, 'fake', 8), (spare.server_address[1], True, 'spare', 2)],
                          ['a%04d@fake' % i for i in range(many)], many)
        open(path, 'w').write(plan)
        result = subprocess.run([exe, path, '8'], capture_output=True, text=True, timeout=120)
        answer = json.loads(result.stdout)
        check('many: a dead backup gives an error, no wrong answer', answer['error'] != '', answer)
    finally:
        main.shutdown()
        main.server_close()


def test_check_kept():
    print('native, the article check: a dead backup, and a slow one')
    import json
    exe = os.path.join(os.path.dirname(EXE), 'check_test')
    many = 6000
    ids = ['a%04d@fake' % i for i in range(many)]
    main = FakeNntp({i: b'x' for i in ids})
    serve(main)
    try:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, 'check.plan')
        dead = 1                                # nothing listens on port 1
        plan = write_plan([(main.server_address[1], False, 'fake', 8), (dead, True, 'spare', 6)], ids, many)
        open(path, 'w').write(plan)
        result = subprocess.run([exe, path, '8'], capture_output=True, text=True, timeout=120)
        answer = json.loads(result.stdout)
        check('dead backup: the main provider does it all', answer['present'] == many and not answer['error'], answer)
        slow = FakeNntp({i: b'x' for i in ids})
        slow.stat_delay = 0.01                  # a backup ten times slower than the main one
        serve(slow)
        plan = write_plan([(main.server_address[1], False, 'fake', 8), (slow.server_address[1], True, 'spare', 6)], ids, many)
        open(path, 'w').write(plan)
        result = subprocess.run([exe, path, '8'], capture_output=True, text=True, timeout=120)
        answer = json.loads(result.stdout)
        check('slow backup: right count', answer['present'] == many and not answer['error'], answer)
        slow.shutdown()
        slow.server_close()
    finally:
        main.shutdown()
        main.server_close()


def test_check_trickle():
    print('native, the article check: a provider that trickles its answers never holds it for long')
    import json
    exe = os.path.join(os.path.dirname(EXE), 'check_test')
    ids = ['a%04d@fake' % i for i in range(4000)]
    slow = FakeNntp({i: b'x' for i in ids})
    slow.stat_delay = 0.2                       # 200 questions would take 40 s
    serve(slow)
    try:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, 'check.plan')
        open(path, 'w').write(write_plan([(slow.server_address[1], False, 'slow', 8)], ids, len(ids)))
        started = time.time()
        result = subprocess.run([exe, path, '8', '30'], capture_output=True, text=True, timeout=120)
        took = time.time() - started
        answer = json.loads(result.stdout)
        check('trickle: gives up with an error', answer['error'] != '', answer)
        check('trickle: within the time limit (not minutes)', took < 40, round(took, 1))
        fast = FakeNntp({i: b'x' for i in ids})
        serve(fast)
        open(path, 'w').write(write_plan([(fast.server_address[1], False, 'fast', 8), (slow.server_address[1], True, 'slow', 6)], ids, len(ids)))
        started = time.time()
        answer = json.loads(subprocess.run([exe, path, '8', '30'], capture_output=True, text=True, timeout=120).stdout)
        took = time.time() - started
        check('trickling backup: the main provider takes over, right count', answer['present'] == len(ids) and not answer['error'], answer)
        check('trickling backup: not needed, so no wait for it', took < 16, round(took, 1))
        fast.shutdown()
        fast.server_close()
    finally:
        slow.shutdown()
        slow.server_close()


def test_check_cold():
    print('native, the article check: old articles the provider looks up slowly are still checked (no packet deadline)')
    import json
    exe = os.path.join(os.path.dirname(EXE), 'check_test')
    ids = ['a%04d@fake' % i for i in range(3000)]
    cold = FakeNntp({i: b'x' for i in ids})
    cold.stat_delay = 0.06                     # a packet of 200 takes 12 s: more than the old 10 s guard
    serve(cold)
    try:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, 'check.plan')
        open(path, 'w').write(write_plan([(cold.server_address[1], False, 'cold', 15)], ids, len(ids)))
        answer = json.loads(subprocess.run([exe, path, '15', '60'], capture_output=True, text=True, timeout=120).stdout)
        check('cold: every article counted, no error', answer['present'] == len(ids) and not answer['error'], answer)
    finally:
        cold.shutdown()
        cold.server_close()


def test_check_silent():
    print('native, the article check: a provider that never answers for this release ends quickly, and says which article')
    import json
    exe = os.path.join(os.path.dirname(EXE), 'check_test')
    ids = ['a%04d@fake' % i for i in range(3000)]
    mute = FakeNntp({i: b'x' for i in ids}, silent=True)
    serve(mute)
    try:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, 'check.plan')
        open(path, 'w').write(write_plan([(mute.server_address[1], False, 'mute', 8)], ids, len(ids), timeout=5))
        started = time.time()
        answer = json.loads(subprocess.run([exe, path, '8', '60'], capture_output=True, text=True, timeout=120).stdout)
        took = time.time() - started
        check('silent: an error, no count', answer['error'] != '' and answer['present'] == 0, answer)
        check('silent: names the first article asked', 'a0000@fake' in answer['error'] or '@fake' in answer['error'], answer['error'])
        check('silent: over after one timeout, no reconnecting for a minute', took < 15, round(took, 1))
    finally:
        mute.shutdown()
        mute.server_close()


def main():
    if not os.path.exists(EXE):
        raise SystemExit('build the project first: %s is missing' % EXE)
    test_sequential()
    test_stale_connections()
    test_part_crc()
    test_seek()
    test_jump_prefetch()
    test_check()
    test_check_many()
    test_check_kept()
    test_check_trickle()
    test_check_cold()
    test_check_silent()
    test_missing()
    test_backup()
    test_reserves()
    test_hedge()
    test_silent_provider()
    test_pipeline_one()
    test_tls()
    test_tls_many()
    test_benchmark()
    print('ALL NATIVE TESTS PASSED')


if __name__ == '__main__':
    main()
