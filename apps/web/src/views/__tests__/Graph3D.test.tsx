import React from 'react';
import {cleanup,fireEvent,render,screen,act} from '@testing-library/react';
import {afterEach,beforeEach,describe,it,expect,vi} from 'vitest';
import {Graph3DView} from '@/components/Graph3DView';
import {project3d} from '@/lib/graph3d';
import type {GraphData} from '@/lib/api';
const data:GraphData={nodes:[{id:'a',label:'ทดสอบ A',type:'concept',summary:'test',domains:[]},{id:'b',label:'B',type:'source',summary:'',domains:[]}],edges:[{id:'a-b',source:'a',target:'b',label:'derived_from'}]};
beforeEach(()=>{vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));vi.useFakeTimers();});
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals();});
describe('3D graph',()=>{
 it('distinguishes a slow mouse drag starting on a node from a click',()=>{
  render(<Graph3DView graphData={data} liveEvents={[]} onNodeClick={()=>{}}/>);
  const globe=screen.getByRole('group',{name:'Interactive 3D knowledge graph'});
  Object.defineProperty(globe,'setPointerCapture',{value:vi.fn()});
  const node=screen.getByRole('button',{name:'Inspect ทดสอบ A'});
  const start=node.getAttribute('transform');
  const pointer={pointerId:1,button:0,clientY:120};
  fireEvent.pointerDown(node,{...pointer,clientX:100});
  for(let x=101;x<=112;x++) fireEvent.pointerMove(globe,{...pointer,clientX:x});
  fireEvent.pointerUp(globe,{...pointer,clientX:112});
  expect(node.getAttribute('transform')).not.toBe(start);
  expect(screen.queryByText('Open in Knowledge Base →')).toBeNull();
  fireEvent.pointerDown(node,{...pointer,clientX:100});
  fireEvent.pointerUp(globe,{...pointer,clientX:100});
  expect(screen.getByText('Open in Knowledge Base →')).toBeTruthy();
 });
 it('rotates real depth and resets without mutating knowledge coordinates',()=>{
  const open=vi.fn();render(<Graph3DView graphData={data} liveEvents={[]} onNodeClick={open}/>);
  const node=screen.getByRole('button',{name:'Inspect ทดสอบ A'}), start=node.getAttribute('transform');
  fireEvent.change(screen.getByLabelText('Rotate Y'),{target:{value:'90'}});expect(node.getAttribute('transform')).not.toBe(start);
  fireEvent.click(screen.getByText('Reset 3D view'));expect(node.getAttribute('transform')).toBe(start);
  fireEvent.keyDown(node,{key:'Enter'});fireEvent.click(screen.getByText('Open in Knowledge Base →'));expect(open).toHaveBeenCalledWith('a');
  expect((screen.getByText('Auto rotate') as HTMLButtonElement).disabled).toBe(true);
 });
 it('shows only genuine event targets, expires them and does not replay stale events',()=>{
  const event={id:12,timestamp:'2026-11-29',kind:'search_completed' as const,channel:'mcp',outcome:'success',object_ids:['a'],expiresAt:Date.now()+8000};
  const view=render(<Graph3DView graphData={data} liveEvents={[event]} onNodeClick={()=>{}}/>);
  expect(view.container.querySelectorAll('[data-live-particle]').length).toBe(1);
  act(()=>vi.advanceTimersByTime(8001));expect(view.container.querySelector('[data-live-event]')).toBeNull();
  view.unmount();const again=render(<Graph3DView graphData={data} liveEvents={[event]} onNodeClick={()=>{}}/>);expect(again.container.querySelector('[data-live-event]')).toBeNull();
 });
 it('projects depth with perspective instead of a flat image rotation',()=>{
  const camera={yaw:0,pitch:0,roll:0,zoom:1};
  expect(project3d({x:100,y:0,z:-200},camera).x).toBeGreaterThan(project3d({x:100,y:0,z:200},camera).x);
  expect(project3d({x:100,y:0,z:0},{...camera,yaw:90}).x).toBeCloseTo(500);
 });
});
