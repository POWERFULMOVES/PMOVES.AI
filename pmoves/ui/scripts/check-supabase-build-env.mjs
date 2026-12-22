#!/usr/bin/env node
// Refuse to bake a stale Supabase anon key into the pmoves-ui bundle.
//
// NEXT_PUBLIC_* values are inlined at BUILD time: whatever key is present when
// `next build` runs ships to every browser, and to the server-side Supabase
// client behind /api/health. So the key that reaches this Dockerfile matters.
//
// It is trustworthy only when it came through `make -C pmoves ui-build`
// (pmoves/tools/ui_build_env.py). That gate sources the key from env.shared —
// the durable file, never the last-wins `--env-file` chain, which can hand back
// a stale env.tier-ui key (PR #3604) — verifies it against env.shared's own JWT
// secret, and passes UI_BUILD_ANON_KEY_SHA256 = sha256(key) beside it. That
// digest is how this script tells "the key the gate verified" from "a key
// handed in some other way".
//
// Exit 0  no key at all (build-phase placeholders, e.g. a bare CI build), or the
//         key is the one the gate verified.
// Exit 1  a non-empty key that did not come through the gate, is not the gate's
//         key, or is JWT-shaped and stale (expired, or not the anon role).

import { createHash, timingSafeEqual } from 'node:crypto';

const KEY = 'NEXT_PUBLIC_SUPABASE_ANON_KEY';
const DIGEST = 'UI_BUILD_ANON_KEY_SHA256';

const key = process.env[KEY] || '';
const digest = (process.env[DIGEST] || '').toLowerCase();

function say(message) {
  console.error(`pmoves-ui build: ${message}`);
}

function refuse(reason) {
  say(`REFUSED - ${reason}`);
  say(`${KEY} is inlined at build time, so baking it ships a broken Supabase client to every browser.`);
  say('Build through `make -C pmoves ui-build`: tools/ui_build_env.py sources and verifies the key from env.shared.');
  process.exit(1);
}

function decodeSegment(segment) {
  const padded = segment.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (segment.length % 4)) % 4);
  return JSON.parse(Buffer.from(padded, 'base64').toString('utf8'));
}

// Independent of the gate: the cheap facts a stale key cannot fake. Returns a
// description of the key when it is fine, or calls refuse().
function checkJwtShape(token) {
  const parts = token.split('.');
  if (parts.length !== 3) return ''; // not a JWT (an opaque sb_publishable_* key): nothing to read here
  let payload;
  try {
    payload = decodeSegment(parts[1]);
  } catch {
    refuse('the key is JWT-shaped but its claims do not decode');
  }
  if (payload.role !== 'anon') {
    const shown = typeof payload.role === 'string' && payload.role.length <= 32 ? `'${payload.role}'` : typeof payload.role;
    refuse(`the key's role claim is ${shown}, not 'anon'`);
  }
  if (typeof payload.exp === 'number' && payload.exp * 1000 <= Date.now()) {
    refuse(`the key expired at ${new Date(payload.exp * 1000).toISOString()}`);
  }
  return typeof payload.exp === 'number' ? ` (role=anon, exp=${new Date(payload.exp * 1000).toISOString()})` : ' (role=anon)';
}

if (!key) {
  say(`no ${KEY} supplied - building with the build-phase placeholders (this image cannot reach Supabase).`);
  say('Run `make -C pmoves ui-build` to bake a verified key.');
  process.exit(0);
}

if (!digest) {
  refuse(`a ${KEY} was supplied without going through the build gate`);
}

const actual = createHash('sha256').update(key, 'utf8').digest('hex');
// The shape test comes first: timingSafeEqual throws on unequal buffer lengths,
// and Buffer.from stops at the first non-hex character of a malformed digest.
if (!/^[0-9a-f]{64}$/.test(digest) || !timingSafeEqual(Buffer.from(actual, 'hex'), Buffer.from(digest, 'hex'))) {
  refuse('the key is not the one the build gate verified against env.shared (sha256 mismatch)');
}

say(`anon key accepted: it is the key tools/ui_build_env.py verified against env.shared${checkJwtShape(key)}.`);
