import React from 'react';
import {act, cleanup, render, screen} from '@testing-library/react';
import {afterEach, it, expect, vi} from 'vitest';
import {LiveWriteStatus} from '@/components/LiveWriteStatus';
import {LiveWrite, useLiveGraph} from '@/lib/useLiveGraph';
import {apiFetch} from '@/lib/api';
vi.mock('@/lib/api',()=>({getApiBase:()=>'/api',apiFetch:vi.fn()}));
afterEach(()=>{cleanup();vi.useRealTimers();vi.resetAllMocks();});
const write=(state:LiveWrite['state'],id=1):LiveWrite=>({id,operation_id:String(id),kind:state==='writing'?'knowledge_write_started':'knowledge_saved',timestamp:'',channel:'application',object_ids:['a'],outcome:'success',state,observedAt:Date.now()});
const response=(data:unknown)=>({ok:true,json:async()=>data}) as Response;
function Feed(){const live=useLiveGraph();return <LiveWriteStatus {...live}/>;}

it('shows green connected Live, counts concurrent writes, stops pencil when disconnected',()=>{
 const writes=[write('writing'),write('writing',2)];
 const view=render(<LiveWriteStatus connected status="เชื่อมต่อแล้ว" writes={writes}/>);
 expect(screen.getByTestId('live-dot').className).toContain('bg-emerald-400');
 expect(screen.getByText('กำลังบันทึก… (2)')).toBeTruthy();
 view.rerender(<LiveWriteStatus connected={false} status="ขาดการเชื่อมต่อ" writes={writes}/>);
 expect(screen.queryByText(/กำลังบันทึก/)).toBeNull();
 expect(screen.getByText('ยังยืนยันผลการบันทึกไม่ได้ (2)')).toBeTruthy();
});
it('shows failures separately from committed Markdown and expires success',async()=>{
 vi.useFakeTimers();
 render(<LiveWriteStatus connected status="เชื่อมต่อแล้ว" writes={[
  {...write('saved'),expiresAt:Date.now()+2000},write('failed',2),{...write('failed',3),canonical_saved:true}
 ]}/>);
 expect(screen.getByText('บันทึกไม่สำเร็จ (1)')).toBeTruthy();
 expect(screen.getByText(/Markdown บันทึกแล้ว/)).toBeTruthy();
 expect(screen.getByText('บันทึกสำเร็จ (1)')).toBeTruthy();
 await act(async()=>{await vi.advanceTimersByTimeAsync(2000);});
 expect(screen.queryByText(/บันทึกสำเร็จ/)).toBeNull();
});
it('a stale observation never leaves a permanent writing animation',async()=>{
 vi.useFakeTimers();render(<LiveWriteStatus connected status="เชื่อมต่อแล้ว" writes={[write('writing')]}/>);
 await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
 expect(screen.queryByText(/กำลังบันทึก/)).toBeNull();
 expect(screen.getByText(/ยังยืนยันผล/)).toBeTruthy();
});
it('uses latest write snapshot, not start/search/MCP events; finishes fast writes without fake pencil',async()=>{
 vi.useFakeTimers();
 vi.mocked(apiFetch).mockResolvedValueOnce(response({cursor:3,events:[{id:1,kind:'knowledge_write_started'},{id:2,kind:'search_completed'},{id:3,kind:'mcp_called'}],writes:[]}))
 .mockResolvedValueOnce(response({cursor:4,events:[{id:4,kind:'knowledge_saved'}],writes:[{...write('saved'),expires_in_ms:2000}]}))
 .mockResolvedValueOnce(response({cursor:0,events:[],writes:[],reset:true}));
 render(<Feed/>);await act(async()=>{});
 expect(screen.queryByText(/กำลังบันทึก|บันทึกสำเร็จ/)).toBeNull();
 await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});
 expect(screen.getByText('บันทึกสำเร็จ (1)')).toBeTruthy();
 expect(screen.queryByText(/กำลังบันทึก/)).toBeNull();
 await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});
 expect(screen.queryByText(/บันทึกสำเร็จ/)).toBeNull();
});
