import { describe, it, expect, beforeEach } from 'vitest';
import { getServerToken, initServerToken, setServerToken } from '../base';
import { buildPairingLink, pairingAlternates, pairingHost } from '../pairing';

/** ADR-0134 points 5 and 6: how a device is paired, and how the admin receives a token. */

describe('token handed over in the fragment', () => {
  beforeEach(async () => {
    localStorage.clear();
    await setServerToken('');
    window.history.replaceState(null, '', '/');
  });

  it('is stored, and removed from the address bar', async () => {
    window.history.replaceState(null, '', '/server/access#token=tok-from-the-app');
    await initServerToken();
    expect(getServerToken()).toBe('tok-from-the-app');
    expect(localStorage.getItem('familiar_server_token')).toBe('tok-from-the-app');
    expect(window.location.hash).toBe('');
    expect(window.location.pathname).toBe('/server/access');
  });

  it('keeps any other fragment parameters', async () => {
    window.history.replaceState(null, '', '/#token=t&tab=2');
    await initServerToken();
    expect(window.location.hash).toBe('#tab=2');
  });

  it('leaves a stored token alone when there is none in the fragment', async () => {
    await setServerToken('stored');
    await initServerToken();
    expect(getServerToken()).toBe('stored');
  });
});

describe('pairing link', () => {
  const info = {
    server_id: 'id-1',
    server_name: 'Studio MacBook',
    token: 'tok/+=',
    port: 4400,
    addresses: ['192.168.1.20'],
  };

  it('uses the host this page was loaded from', () => {
    const target = pairingHost(info, { hostname: 'nas.tailnet.ts.net', port: '4400', protocol: 'http:' });
    expect(target).toEqual({ host: 'nas.tailnet.ts.net', port: 4400, scheme: 'http' });
  });

  it('falls back to a LAN address when the page is on loopback, which a phone cannot reach', () => {
    const target = pairingHost(info, { hostname: '127.0.0.1', port: '4400', protocol: 'http:' });
    expect(target).toEqual({ host: '192.168.1.20', port: 4400, scheme: 'http' });
  });

  it('keeps https when the page was loaded over it, as a NAS behind `tailscale serve` is', () => {
    const target = pairingHost(info, { hostname: 'nas.tailnet.ts.net', port: '8443', protocol: 'https:' });
    expect(target).toEqual({ host: 'nas.tailnet.ts.net', port: 8443, scheme: 'https' });
    const params = new URL(buildPairingLink(info, target!).replace('familiar://', 'http://x/')).searchParams;
    expect(params.get('scheme')).toBe('https');
    expect(params.get('port')).toBe('8443');
  });

  it('falls back to plain http on the LAN even when the loopback page was https', () => {
    const target = pairingHost(info, { hostname: 'localhost', port: '', protocol: 'https:' });
    expect(target?.scheme).toBe('http');
  });

  it('leaves http implicit, so a link an older app reads is unchanged', () => {
    const link = buildPairingLink(info, { host: '192.168.1.20', port: 4400, scheme: 'http' });
    expect(link).not.toContain('scheme=');
  });

  it('has nowhere to point when loopback is all there is', () => {
    expect(pairingHost({ ...info, addresses: [] }, { hostname: 'localhost', port: '4400', protocol: 'http:' })).toBeNull();
  });

  it('encodes every value so a token survives being a URL parameter', () => {
    const link = buildPairingLink(info, { host: '192.168.1.20', port: 4400 });
    expect(link.startsWith('familiar://pair?')).toBe(true);
    const params = new URL(link.replace('familiar://', 'http://x/')).searchParams;
    expect(Object.fromEntries(params)).toEqual({
      id: 'id-1',
      name: 'Studio MacBook',
      host: '192.168.1.20',
      port: '4400',
      token: 'tok/+=',
    });
  });
});

describe('further addresses (ADR-0187)', () => {
  const info = {
    server_id: 'id-1',
    server_name: 'NAS',
    token: 'tok',
    port: null,
    addresses: ['172.17.0.2'],
    alternates: [
      { url: 'http://10.0.0.130:4400', source: 'reached' as const },
      { url: 'https://nas.tailnet.ts.net:8443', source: 'reached' as const },
      { url: 'http://127.0.0.1:4400', source: 'owner' as const },
      { url: 'http://[fe80::1]:4400', source: 'owner' as const },
    ],
  };
  const page = { hostname: 'nas.tailnet.ts.net', port: '8443', protocol: 'https:' };

  it('carries the other addresses after the page, without repeating it or loopback', () => {
    const target = pairingHost(info, page)!;
    const alts = pairingAlternates(info, target);
    expect(alts).toEqual([
      { host: '10.0.0.130', port: 4400, scheme: 'http' },
      { host: 'fe80::1', port: 4400, scheme: 'http' },
    ]);
    const params = new URL(buildPairingLink(info, target, alts).replace('familiar://', 'http://x/')).searchParams;
    expect(params.get('host')).toBe('nas.tailnet.ts.net');
    expect(params.getAll('alt')).toEqual(['http://10.0.0.130:4400', 'http://[fe80::1]:4400']);
  });

  it('writes no alt at all when there is nothing else, so the link is what it was', () => {
    const link = buildPairingLink(info, { host: '10.0.0.130', port: 4400, scheme: 'http' });
    expect(link).not.toContain('alt=');
  });

  it('carries at most eight', () => {
    const many = {
      alternates: Array.from({ length: 12 }, (_, i) => ({ url: `http://10.0.0.${i + 1}:4400`, source: 'owner' as const })),
    };
    expect(pairingAlternates(many, { host: 'nas', port: 4400, scheme: 'http' })).toHaveLength(8);
  });
});

