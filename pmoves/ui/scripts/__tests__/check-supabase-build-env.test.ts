/**
 * @jest-environment node
 *
 * pmoves-ui must never bake a stale Supabase anon key. NEXT_PUBLIC_* is inlined
 * at build time, so the key present at `next build` ships to every browser; the
 * old compose expression read it from the last-wins `--env-file` chain, which
 * can hand back a stale env.tier-ui key (PR #3604). The Dockerfile runs
 * scripts/check-supabase-build-env.mjs before `next build`; it accepts a key
 * only when it is the one `make -C pmoves ui-build` verified against env.shared
 * (proved by the sha256 the gate passes beside it).
 */
import { spawnSync } from 'node:child_process';
import { createHash, createHmac } from 'node:crypto';
import path from 'node:path';

const SCRIPT = path.resolve(__dirname, '..', 'check-supabase-build-env.mjs');
const KEY = 'NEXT_PUBLIC_SUPABASE_ANON_KEY';
const DIGEST = 'UI_BUILD_ANON_KEY_SHA256';

// 2100-01-01: far enough that this suite does not start failing one day.
const FAR_FUTURE = 4102444800;
const LONG_AGO = 1641769200;

const sha256 = (value: string): string => createHash('sha256').update(value, 'utf8').digest('hex');

function jwt(role: string, exp: number): string {
  const b64 = (payload: object): string => Buffer.from(JSON.stringify(payload), 'utf8').toString('base64url');
  const head = b64({ alg: 'HS256', typ: 'JWT' });
  const body = b64({ role, iss: 'supabase-local', iat: LONG_AGO, exp });
  const sig = createHmac('sha256', 'test-jwt-secret').update(`${head}.${body}`).digest('base64url');
  return `${head}.${body}.${sig}`;
}

function run(key: string, digest: string): { status: number | null; out: string } {
  // Clear the host's own values first, so a developer shell that exported the
  // real key cannot decide the outcome of a test.
  const env: NodeJS.ProcessEnv = { ...process.env };
  delete env[KEY];
  delete env[DIGEST];
  env[KEY] = key;
  env[DIGEST] = digest;
  const result = spawnSync(process.execPath, [SCRIPT], { encoding: 'utf8', env });
  return { status: result.status, out: `${result.stdout}${result.stderr}` };
}

const ANON = jwt('anon', FAR_FUTURE);

describe('check-supabase-build-env (the Dockerfile step before `next build`)', () => {
  it('passes with no key at all: a bare build uses the build-phase placeholders', () => {
    const { status, out } = run('', '');
    expect(status).toBe(0);
    expect(out).toContain('building with the build-phase placeholders');
    expect(out).toContain('make -C pmoves ui-build');
  });

  it('accepts the key the build gate verified, and says what it checked', () => {
    const { status, out } = run(ANON, sha256(ANON));
    expect(status).toBe(0);
    expect(out).toContain('verified against env.shared');
    expect(out).toContain('role=anon');
  });

  it('accepts an opaque new-model publishable key that came through the gate', () => {
    const { status, out } = run('sb_publishable_abcdefghijklmnop', sha256('sb_publishable_abcdefghijklmnop'));
    expect(status).toBe(0);
    expect(out).toContain('accepted');
  });

  it('refuses a key that was supplied without going through the gate', () => {
    const { status, out } = run(ANON, '');
    expect(status).toBe(1);
    expect(out).toContain('REFUSED');
    expect(out).toContain('without going through the build gate');
  });

  it('refuses a key that is not the one the gate verified (sha256 mismatch)', () => {
    const { status, out } = run(ANON, sha256('a-different-key'));
    expect(status).toBe(1);
    expect(out).toContain('sha256 mismatch');
  });

  it('refuses, rather than crashes on, a malformed digest', () => {
    const { status, out } = run(ANON, 'not-a-digest');
    expect(status).toBe(1);
    expect(out).toContain('REFUSED');
  });

  it('refuses an expired key even when the digest matches', () => {
    const expired = jwt('anon', LONG_AGO);
    const { status, out } = run(expired, sha256(expired));
    expect(status).toBe(1);
    expect(out).toContain(`expired at ${new Date(LONG_AGO * 1000).toISOString()}`);
  });

  it('refuses a service_role key: it must never be inlined into a public bundle', () => {
    const serviceRole = jwt('service_role', FAR_FUTURE);
    const { status, out } = run(serviceRole, sha256(serviceRole));
    expect(status).toBe(1);
    expect(out).toContain("role claim is 'service_role', not 'anon'");
  });

  it('refuses a JWT-shaped key whose claims do not decode', () => {
    const broken = `eyJhbGciOiJIUzI1NiJ9.not-json.${ANON.split('.')[2]}`;
    const { status, out } = run(broken, sha256(broken));
    expect(status).toBe(1);
    expect(out).toContain('claims do not decode');
  });

  it('never prints the key, whichever way it decides', () => {
    const serviceRole = jwt('service_role', FAR_FUTURE);
    for (const [key, digest] of [
      [ANON, sha256(ANON)],
      [ANON, ''],
      [ANON, sha256('other')],
      [serviceRole, sha256(serviceRole)],
    ] as const) {
      expect(run(key, digest).out).not.toContain(key.split('.')[1]);
    }
  });
});
