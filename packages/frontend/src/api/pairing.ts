/**
 * Pairing a device with this server (ADR-0134), through the generated client (ADR-0129).
 *
 * A pairing link is `familiar://pair?id=…&name=…&host=…&port=…&token=…`. The server supplies
 * everything but the host, because only this page knows how the server is being reached: the host
 * it was loaded from is the one a phone on the same network, or tailnet, can also use. The exception
 * is loopback. A page opened on the server's own machine at `127.0.0.1` falls back to the server's
 * LAN addresses, since a phone cannot reach `127.0.0.1`.
 *
 * **The scheme travels too, as `scheme=https`, and only when it is https.** A NAS reached over
 * Tailscale is usually `https://host:8443`, served by `tailscale serve`, and that port speaks
 * nothing else; the app built every paired address as `http://`, so a code scanned from that page
 * pointed the phone at a port that could not answer it. `http` stays implicit, so every link an
 * older app can already read is byte-for-byte what it was.
 *
 * **Further addresses travel as repeated `alt=scheme://host:port` (ADR-0187).** The address this
 * page used is not always one the phone can use: a page opened over Tailscale shows a code a phone
 * on home Wi-Fi cannot follow, and a browser refused the LAN by macOS cannot open the LAN page at
 * all. So the link also carries the server's other addresses (`PairingInfo.alternates`), and the
 * phone tries them all before it sends the token. `host`/`port`/`scheme` stay the first choice, and
 * an app that does not know `alt` ignores it.
 */

import {
  authAddPairingAddress,
  authGetPairing,
  authRemovePairingAddress,
  authGetToken,
  authIssueToken,
  type PairingAddress,
  type PairingInfo,
  type TokenStatus,
} from '@familiar/api-client';

export type { PairingAddress, PairingInfo, TokenStatus };

/** At most this many `alt` addresses in a link, as the apps accept (ADR-0187 point 1). */
export const MAX_ALTERNATES = 8;

const LOOPBACK = new Set(['localhost', '127.0.0.1', '::1', '[::1]']);

export function isLoopbackHost(hostname: string): boolean {
  return LOOPBACK.has(hostname) || hostname.startsWith('127.');
}

export type PairingTarget = { host: string; port: number; scheme: 'http' | 'https' };

/** Where a phone should connect, given where this page was loaded from. `null` if nowhere works. */
export function pairingHost(
  info: Pick<PairingInfo, 'addresses' | 'port'>,
  location: { hostname: string; port: string; protocol: string },
): PairingTarget | null {
  const secure = location.protocol === 'https:';
  const pagePort = location.port ? Number(location.port) : secure ? 443 : 80;
  if (!isLoopbackHost(location.hostname)) {
    return { host: location.hostname, port: pagePort, scheme: secure ? 'https' : 'http' };
  }
  // The server's own LAN listener is plain http (ADR-0134 point 2), whatever this page used.
  const lan = info.addresses[0];
  if (!lan) return null;
  return { host: lan, port: info.port ?? pagePort, scheme: 'http' };
}

/** `scheme://host:port`, bracketing an IPv6 literal. */
export function targetUrl(target: PairingTarget): string {
  const host = target.host.includes(':') && !target.host.startsWith('[') ? `[${target.host}]` : target.host;
  return `${target.scheme}://${host}:${target.port}`;
}

function parseTarget(url: string): PairingTarget | null {
  try {
    const parsed = new URL(url);
    const scheme = parsed.protocol.replace(':', '');
    if (scheme !== 'http' && scheme !== 'https') return null;
    const port = parsed.port ? Number(parsed.port) : scheme === 'https' ? 443 : 80;
    return { host: parsed.hostname.replace(/^\[|\]$/g, ''), port, scheme };
  } catch {
    return null;
  }
}

/**
 * The addresses a link carries after `primary`, in the server's order, without repeating `primary`
 * or one another. Loopback is never among them: a phone cannot reach it.
 */
export function pairingAlternates(
  info: Pick<PairingInfo, 'alternates'>,
  primary: PairingTarget,
): PairingTarget[] {
  const seen = new Set([targetUrl(primary)]);
  const found: PairingTarget[] = [];
  for (const { url } of info.alternates ?? []) {
    const target = parseTarget(url);
    if (!target || isLoopbackHost(target.host)) continue;
    const key = targetUrl(target);
    if (seen.has(key)) continue;
    seen.add(key);
    found.push(target);
    if (found.length === MAX_ALTERNATES) break;
  }
  return found;
}

export function buildPairingLink(
  info: Pick<PairingInfo, 'server_id' | 'server_name' | 'token'>,
  target: { host: string; port: number; scheme?: 'http' | 'https' },
  alternates: PairingTarget[] = [],
): string {
  const params = new URLSearchParams({
    id: info.server_id,
    name: info.server_name,
    host: target.host,
    port: String(target.port),
    token: info.token,
  });
  if (target.scheme === 'https') params.set('scheme', 'https');
  for (const alt of alternates.slice(0, MAX_ALTERNATES)) params.append('alt', targetUrl(alt));
  return `familiar://pair?${params.toString()}`;
}

export const pairingApi = {
  tokenStatus: async (): Promise<TokenStatus> => {
    const { data } = await authGetToken({ throwOnError: true });
    return data;
  },
  /** Mint a token. The first one needs nothing; replacing one needs the current one (sent by base.ts). */
  issueToken: async (): Promise<string> => {
    const { data } = await authIssueToken({ throwOnError: true });
    return data.token;
  },
  pairing: async (): Promise<PairingInfo> => {
    const { data } = await authGetPairing({ throwOnError: true });
    return data;
  },
  /** Add an address pairing links carry. Returns every address now carried. */
  addAddress: async (url: string): Promise<PairingAddress[]> => {
    const { data } = await authAddPairingAddress({ body: { url }, throwOnError: true });
    return data;
  },
  removeAddress: async (url: string): Promise<PairingAddress[]> => {
    const { data } = await authRemovePairingAddress({ query: { url }, throwOnError: true });
    return data;
  },
};
