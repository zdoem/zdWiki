import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { GraphView } from '@/components/GraphView';
import { GraphData } from '@/lib/api';

vi.mock('reactflow', async () => {
  const { useState } = await import('react');
  const useItems = (initial: unknown[]) => {
    const [items, setItems] = useState(initial);
    return [items, setItems, vi.fn()];
  };
  return {
    default: ({ nodes, edges }: any) => <div data-testid="graph" data-nodes={JSON.stringify(nodes)} data-edges={JSON.stringify(edges)} />,
    useNodesState: useItems, useEdgesState: useItems,
    Background: () => null, Controls: () => null, MiniMap: () => null, Handle: () => null,
    MarkerType: { ArrowClosed: 'arrowclosed' }, Position: { Top: 'top', Bottom: 'bottom' }, BackgroundVariant: { Dots: 'dots' },
  };
});
const data: GraphData = {
  nodes: [{ id: 'a', label: 'Source', type: 'source', summary: '', domains: [] }, { id: 'b', label: 'Knowledge', type: 'concept', summary: '', domains: [] }],
  edges: [{ id: 'b-a', source: 'b', target: 'a', label: 'derived_from' }],
};
let reduced = false;
let change: (() => void) | undefined;
const remove = vi.fn();
beforeEach(() => {
  reduced = false; change = undefined; remove.mockClear();
  vi.stubGlobal('matchMedia', () => ({
    get matches() { return reduced; },
    addEventListener: (_: string, listener: () => void) => { change = listener; },
    removeEventListener: remove,
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const edges = () => JSON.parse(screen.getByTestId('graph').getAttribute('data-edges')!);

describe('Graph relationship animation', () => {
  it('keeps relations static in live mode and animates only actual event links', () => {
    vi.useFakeTimers();
    const event = { id: 9, kind: 'knowledge_saved' as const, channel: 'application', outcome: 'success', timestamp: '2026-11-29', object_ids: ['a'], expiresAt: Date.now() + 8000 };
    render(<GraphView graphData={data} liveEvents={[event]} />);
    expect(edges().find((e: any) => e.source === 'b').animated).toBe(false);
    expect(edges().find((e: any) => e.source === 'live-event-9')).toMatchObject({target: 'a', animated: true});
    fireEvent.click(screen.getByRole('button', {name: 'Pause graph animation'}));
    expect(edges().every((e: any) => !e.animated)).toBe(true);
    act(() => vi.advanceTimersByTime(8001));
    expect(edges().some((e: any) => e.source === 'live-event-9')).toBe(false);
    vi.useRealTimers();
  });
  it('animates the global graph, pauses and changes speed without relayout or reversing links', () => {
    render(<GraphView graphData={data} />);
    const positions = screen.getByTestId('graph').getAttribute('data-nodes');
    expect(edges()[0]).toMatchObject({ source: 'b', target: 'a', animated: true, markerEnd: { type: 'arrowclosed' } });
    fireEvent.click(screen.getByRole('button', { name: 'Pause graph animation' }));
    expect(edges()[0].animated).toBe(false);
    fireEvent.change(screen.getByLabelText('Graph animation speed'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Play graph animation' }));
    expect(edges()[0].animated).toBe(true);
    expect(edges()[0].style.animationDuration).toBe('1s');
    expect(screen.getByTestId('graph').getAttribute('data-nodes')).toBe(positions);
  });
  it('honors reduced motion and cleans up preference listeners', () => {
    reduced = true;
    const view = render(<GraphView graphData={data} />);
    expect(edges()[0].animated).toBe(false);
    expect((screen.getByRole('button', { name: 'Play graph animation' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole('status').textContent).toContain('Reduce Motion');
    view.unmount();
    expect(remove).toHaveBeenCalledWith('change', change);
  });
  it('disables playback when there are no relations', () => {
    render(<GraphView graphData={{ nodes: [], edges: [] }} />);
    expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(true);
    expect(edges()).toEqual([]);
  });
});
