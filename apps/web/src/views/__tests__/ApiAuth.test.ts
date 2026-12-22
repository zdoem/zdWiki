import {afterEach, describe, expect, it, vi} from 'vitest';
import {apiFetch, getApiBase} from '@/lib/api';

afterEach(()=>vi.unstubAllGlobals());
describe('Browser API authentication',()=>{
  it('uses the current origin for any deployment hostname',()=>{
    vi.stubGlobal('window',{location:{hostname:'wiki.example.com'}});
    expect(getApiBase()).toBe('/api');
  });
  it('sends an expired session to sign-in without storing a token in JavaScript',async()=>{
    const assign=vi.fn();
    vi.stubGlobal('window',{location:{assign}});
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue({status:401}));
    await expect(apiFetch('/api/knowledge')).rejects.toThrow('Sign in');
    expect(assign).toHaveBeenCalledWith('/auth/login');
  });
  it('preserves permission errors without a sign-in redirect loop',async()=>{
    const assign=vi.fn(); const response={status:403};
    vi.stubGlobal('window',{location:{assign}});
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(response));
    expect(await apiFetch('/api/index/rebuild',{method:'POST'})).toBe(response);
    expect(assign).not.toHaveBeenCalled();
  });
  it('bootstraps a localhost session and retries the original write once', async()=>{
    const assign=vi.fn();
    vi.stubGlobal('window',{location:{hostname:'localhost',origin:'http://localhost:3000',href:'http://localhost:3000/knowledge',assign}});
    const response={status:200};
    const fetch=vi.fn().mockResolvedValueOnce({status:401}).mockResolvedValueOnce({status:204}).mockResolvedValueOnce(response);
    vi.stubGlobal('fetch',fetch);
    const init={method:'POST',body:'{"title":"ภาษาไทย English"}'};
    expect(await apiFetch('/api/knowledge',init)).toBe(response);
    expect(fetch.mock.calls[1][0].href).toBe('http://localhost:8000/auth/local-session');
    expect(fetch.mock.calls[1][1].credentials).toBe('include');
    expect(fetch.mock.calls[2]).toEqual(['/api/knowledge',init]);
    expect(assign).not.toHaveBeenCalled();
  });
  it.each(['127.0.0.1','192.0.2.1','wiki.example'])('never bootstraps on %s',async(hostname)=>{
    const assign=vi.fn();
    vi.stubGlobal('window',{location:{hostname,assign}});
    const fetch=vi.fn().mockResolvedValue({status:401});vi.stubGlobal('fetch',fetch);
    await expect(apiFetch('/api/knowledge')).rejects.toThrow('Sign in');
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(assign).toHaveBeenCalledWith('/auth/login');
  });
  it('fails closed when localhost bootstrap cannot prove locality',async()=>{
    const assign=vi.fn();
    vi.stubGlobal('window',{location:{hostname:'localhost',origin:'http://localhost:3000',href:'http://localhost:3000',assign}});
    const fetch=vi.fn().mockResolvedValueOnce({status:401}).mockResolvedValueOnce({status:403});vi.stubGlobal('fetch',fetch);
    await expect(apiFetch('/api/knowledge')).rejects.toThrow('Sign in');
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it('does not replace an explicit token with local owner privileges',async()=>{
    const assign=vi.fn();
    vi.stubGlobal('window',{location:{hostname:'localhost',origin:'http://localhost:3000',href:'http://localhost:3000',assign}});
    const fetch=vi.fn().mockResolvedValue({status:401});vi.stubGlobal('fetch',fetch);
    await expect(apiFetch('/api/knowledge',{headers:{Authorization:'Bearer invalid'}})).rejects.toThrow('Sign in');
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
