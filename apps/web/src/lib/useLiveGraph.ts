"use client";
import { useEffect, useState } from 'react';
import { apiFetch, getApiBase } from './api';

export interface LiveGraphEvent {
  id: number;
  timestamp: string;
  kind: 'knowledge_write_started' | 'knowledge_write_failed' | 'knowledge_saved' | 'search_completed' | 'mcp_called';
  channel: string;
  object_ids: string[];
  outcome: string;
  tool?: string;
  expiresAt?: number;
  operation_id?: string;
  canonical_saved?: boolean;
}
export interface LiveWrite extends LiveGraphEvent {
  state: 'writing' | 'saved' | 'failed' | 'unknown';
  expires_in_ms?: number | null;
  observedAt: number;
}
export const eventLabel = (event: LiveGraphEvent) => event.kind === 'knowledge_saved' ? 'บันทึกสำเร็จ' : event.kind === 'knowledge_write_started' ? 'เริ่มบันทึก' : event.kind === 'knowledge_write_failed' ? (event.canonical_saved ? 'Markdown บันทึกแล้ว แต่ขั้นตอนถัดไปล้มเหลว' : 'บันทึกไม่สำเร็จ') : event.kind === 'search_completed' ? 'ค้นหา' : `MCP ${event.tool || ''}`;

export function useLiveGraph() {
  const [events, setEvents] = useState<LiveGraphEvent[]>([]);
  const [status, setStatus] = useState('กำลังเชื่อมต่อ');
  const [connected, setConnected] = useState(false);
  const [writes, setWrites] = useState<LiveWrite[]>([]);
  useEffect(() => {
    let disposed = false;
    let cursor: number | undefined;
    let timer: ReturnType<typeof setTimeout>;
    let controller: AbortController;
    async function poll() {
      controller = new AbortController();
      const deadline = setTimeout(() => controller.abort(), 5000);
      try {
        const response = await apiFetch(`${getApiBase()}/graph/events${cursor === undefined ? '' : `?after=${cursor}`}`, { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error('Live feed unavailable');
        const data = await response.json();
        if (disposed) return;
        cursor = data.cursor;
        setConnected(true);
        setStatus(data.reset ? 'เชื่อมต่อใหม่หลัง index reset' : 'เชื่อมต่อแล้ว · ตรวจทุก 1 วินาที');
        if (data.reset) setEvents([]);
        const observedAt = Date.now();
        setWrites((data.writes || []).map((write: LiveWrite) => ({...write, observedAt,
          expiresAt: write.expires_in_ms == null ? undefined : observedAt + write.expires_in_ms})));
        if (data.events.length) setEvents(previous => [...previous, ...data.events.map((event: LiveGraphEvent) => ({...event, expiresAt: Date.now() + 8000}))].slice(-20));
      } catch {
        if (!disposed) {
          setConnected(false);
          setStatus('ขาดการเชื่อมต่อ · กำลังลองใหม่');
        }
      } finally {
        clearTimeout(deadline);
        if (!disposed) timer = setTimeout(poll, 1000);
      }
    }
    void poll();
    return () => { disposed = true; controller?.abort(); clearTimeout(timer); };
  }, []);
  return { events, status, connected, writes };
}

export function useActiveGraphEvents(events: LiveGraphEvent[] | undefined) {
  const [active, setActive] = useState<LiveGraphEvent[]>([]);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const timed = (events || []).slice(-3).map(event => ({...event, expiresAt: event.expiresAt ?? Date.now() + 8000}));
    function update() {
      const remaining = timed.filter(event => event.expiresAt > Date.now());
      setActive(remaining);
      if (remaining.length) timer = setTimeout(update, Math.max(1, Math.min(...remaining.map(event => event.expiresAt)) - Date.now()));
    }
    update();
    return () => clearTimeout(timer);
  }, [events]);
  return active;
}
