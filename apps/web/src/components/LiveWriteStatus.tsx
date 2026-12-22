"use client";
import React, { useEffect, useState } from 'react';
import { Pencil, CheckCircle2, AlertCircle, HelpCircle } from 'lucide-react';
import { LiveWrite } from '@/lib/useLiveGraph';

export function LiveWriteStatus({ connected, status, writes }: {
  connected: boolean; status: string; writes: LiveWrite[];
}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!writes.length) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [writes.length]);
  const visible = writes.filter(write => write.expiresAt == null || write.expiresAt > now);
  const active = visible.filter(write => write.state === 'writing' && connected && now - write.observedAt < 5000);
  const uncertain = visible.filter(write => write.state === 'unknown' ||
    (write.state === 'writing' && (!connected || now - write.observedAt >= 5000)));
  const saved = visible.filter(write => write.state === 'saved');
  const failed = visible.filter(write => write.state === 'failed');
  const partial = failed.filter(write => write.canonical_saved);
  return <div className="flex flex-wrap items-center gap-x-4 gap-y-2" role="status" aria-live="polite" aria-atomic="true">
    <span className="inline-flex items-center gap-1.5" title={status}>
      <span data-testid="live-dot" aria-hidden="true" className={`h-2 w-2 rounded-full ${connected ? 'bg-emerald-400' : 'bg-slate-400'}`} />
      <span className={connected ? 'text-emerald-400' : 'text-textMuted'}>{connected ? 'Live' : 'Live ออฟไลน์'}</span>
      <span className="text-textDim">· {status}</span>
    </span>
    {active.length > 0 && <span className="inline-flex items-center gap-1.5 text-amber-400">
      <Pencil size={14} aria-hidden="true" className="live-write-pencil" />กำลังบันทึก… ({active.length})
    </span>}
    {saved.length > 0 && <span className="inline-flex items-center gap-1.5 text-emerald-400">
      <CheckCircle2 size={14} aria-hidden="true" />บันทึกสำเร็จ ({saved.length})
    </span>}
    {failed.length > partial.length && <span className="inline-flex items-center gap-1.5 text-red-400">
      <AlertCircle size={14} aria-hidden="true" />บันทึกไม่สำเร็จ ({failed.length - partial.length})
    </span>}
    {partial.length > 0 && <span className="inline-flex items-center gap-1.5 text-red-400">
      <AlertCircle size={14} aria-hidden="true" />Markdown บันทึกแล้ว แต่ index/ขั้นตอนถัดไปล้มเหลว ({partial.length})
    </span>}
    {uncertain.length > 0 && <span className="inline-flex items-center gap-1.5 text-textMuted">
      <HelpCircle size={14} aria-hidden="true" />ยังยืนยันผลการบันทึกไม่ได้ ({uncertain.length})
    </span>}
  </div>;
}
