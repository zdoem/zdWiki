import React from 'react';
import {act,cleanup,render,screen} from '@testing-library/react';
import {afterEach,it,expect,vi} from 'vitest';
import {useLiveGraph} from '@/lib/useLiveGraph';
import {apiFetch} from '@/lib/api';
vi.mock('@/lib/api',()=>({getApiBase:()=>'/api',apiFetch:vi.fn()}));
function Feed(){const live=useLiveGraph();return <div>{live.status}<span data-testid="events">{live.events.map(e=>e.id).join(',')}</span></div>;}
afterEach(()=>{cleanup();vi.useRealTimers();vi.resetAllMocks();});
it('tails initially, retries from the same cursor, clears on reset and stops polling on unmount',async()=>{
 vi.useFakeTimers();
 const response=(data:unknown)=>({ok:true,json:async()=>data}) as Response;
 vi.mocked(apiFetch).mockResolvedValueOnce(response({cursor:10,events:[]})).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(response({cursor:11,events:[{id:11}]})).mockResolvedValueOnce(response({cursor:0,events:[],reset:true}));
 const view=render(<Feed/>);await act(async()=>{});
 expect(apiFetch).toHaveBeenNthCalledWith(1,'/api/graph/events',expect.anything());
 await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});expect(screen.getByText(/ขาดการเชื่อมต่อ/)).toBeTruthy();
 await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});expect(screen.getByTestId('events').textContent).toBe('11');
 expect(apiFetch).toHaveBeenNthCalledWith(3,'/api/graph/events?after=10',expect.anything());
 await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});expect(screen.getByTestId('events').textContent).toBe('');
 view.unmount();await vi.advanceTimersByTimeAsync(5000);expect(apiFetch).toHaveBeenCalledTimes(4);
});
