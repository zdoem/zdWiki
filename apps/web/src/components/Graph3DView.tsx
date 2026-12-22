"use client";
import React, {useEffect, useMemo, useRef, useState} from 'react';
import {GraphData} from '@/lib/api';
import {LiveGraphEvent, eventLabel, useActiveGraphEvents} from '@/lib/useLiveGraph';
import {DEFAULT_CAMERA, project3d, spherePoint} from '@/lib/graph3d';

const colors: Record<string,string> = {source:'#2dd4bf',concept:'#60a5fa',analysis:'#c084fc',architecture:'#fbbf24',debug_playbook:'#fb7185',pattern:'#a78bfa'};
const wrapAngle = (degrees: number) => ((degrees + 180) % 360 + 360) % 360 - 180;
export function Graph3DView({graphData, liveEvents, onNodeClick}: {graphData:GraphData; liveEvents:LiveGraphEvent[]; onNodeClick:(id:string)=>void}) {
  const [camera,setCamera] = useState(DEFAULT_CAMERA);
  const [rotate,setRotate] = useState(false);
  const [motion,setMotion] = useState(true);
  const [relationFlow, setRelationFlow] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [highlight, setHighlight] = useState<string | null>(null);
  const [reduced,setReduced] = useState(true);
  const [phase,setPhase] = useState(0);
  const [selected,setSelected] = useState<string | null>(null);
  const drag = useRef<{pointerId:number;x:number;y:number;moved:boolean;nodeId?:string} | null>(null);
  const canvas = useRef<SVGSVGElement | null>(null);
  useEffect(() => {
    const element = canvas.current;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      setCamera(c=>({...c,zoom:Math.max(0.5,Math.min(2,c.zoom-event.deltaY*0.001))}));
    };
    element?.addEventListener('wheel', wheel, {passive:false});
    return () => element?.removeEventListener('wheel', wheel);
  }, []);
  const active = useActiveGraphEvents(liveEvents);
  useEffect(()=>{
    const media=window.matchMedia('(prefers-reduced-motion: reduce)');
    const update=()=>setReduced(media.matches); update();
    media.addEventListener('change',update);return()=>media.removeEventListener('change',update);
  },[]);
  useEffect(()=>{
    if(reduced || !motion || (!rotate && !active.length)) return;
    let frame:number, last=0;
    const animate=(time:number)=>{
      if(time-last>=33){
        const elapsed=last ? Math.min(time-last,100) : 0;last=time;
        setPhase((time%2000)/2000);
        if(rotate && !drag.current) setCamera(c=>({...c,yaw:wrapAngle(c.yaw+elapsed*0.012)}));
      }
      frame=requestAnimationFrame(animate);
    };frame=requestAnimationFrame(animate);return()=>cancelAnimationFrame(frame);
  },[active,rotate,reduced,motion]);
  const positions=useMemo(()=>new Map(graphData.nodes.map((node,i)=>[node.id,spherePoint(i,graphData.nodes.length)])),[graphData.nodes]);
  const projected=graphData.nodes.map(node=>({...node,...project3d(positions.get(node.id)!,camera)})).sort((a,b)=>b.depth-a.depth);
  const byId=new Map(projected.map(node=>[node.id,node]));
  const events=active.map((event,i)=>({...event,...project3d({x:-310,y:-90+i*90,z:0},camera)}));
  const picked=graphData.nodes.find(node=>node.id===selected);
  const visibleLabelIds = new Set(projected.slice(-6).map(node => node.id));
  const flowInterval = Math.max(1, Math.ceil(graphData.edges.length / 16));
  function startDrag(event: React.PointerEvent<SVGSVGElement>) {
    if (event.button !== 0 || drag.current) return;
    const nodeId = (event.target as Element).closest('[data-node-id]')?.getAttribute('data-node-id') || undefined;
    drag.current = {pointerId:event.pointerId, x:event.clientX, y:event.clientY, moved:false, nodeId};
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function moveDrag(event: React.PointerEvent<SVGSVGElement>) {
    const gesture = drag.current;
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    const dx = event.clientX - gesture.x, dy = event.clientY - gesture.y;
    if (!gesture.moved && Math.hypot(dx, dy) < 4) return;
    if (!gesture.moved) setDragging(true);
    gesture.moved = true;
    gesture.x = event.clientX;
    gesture.y = event.clientY;
    setCamera(c => ({...c, yaw:wrapAngle(c.yaw - dx * 0.4), pitch:wrapAngle(c.pitch + dy * 0.4)}));
  }
  function finishDrag(event: React.PointerEvent<SVGSVGElement>) {
    const gesture = drag.current;
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    if (event.type === 'pointerup' && !gesture.moved && gesture.nodeId) setSelected(gesture.nodeId);
    drag.current = null;
    setDragging(false);
  }
  return <div className="rounded-xl border border-hairline overflow-hidden" style={{background:'#060a10'}}>
    <div className="flex flex-wrap gap-3 p-3 text-xs items-center border-b border-hairline">
      <span>ลากเพื่อหมุน · ล้อเมาส์ซูม</span>
      <button type="button" className="border rounded px-2 py-1 aria-pressed:border-violet-400" aria-pressed={relationFlow} onClick={()=>setRelationFlow(v=>!v)}>แสดงการไหลของความสัมพันธ์</button>
      <button className="border rounded px-2 py-1" onClick={()=>setCamera(DEFAULT_CAMERA)}>Reset 3D view</button>
      <button className="border rounded px-2 py-1" disabled={reduced} aria-pressed={rotate} onClick={()=>setRotate(v=>!v)}>Auto rotate</button>
      <button className="border rounded px-2 py-1" disabled={reduced} aria-pressed={motion} onClick={()=>setMotion(v=>!v)}>{motion ? 'Pause 3D motion' : 'Play 3D motion'}</button>
      {(['pitch','yaw','roll'] as const).map((axis,i)=><label key={axis}>{['X','Y','Z'][i]} <input aria-label={`Rotate ${['X','Y','Z'][i]}`} type="range" min="-180" max="180" value={camera[axis]} onChange={e=>setCamera(c=>({...c,[axis]:Number(e.target.value)}))} style={{width:80}} /></label>)}
      <label>Zoom <input aria-label="3D zoom" type="range" min="0.5" max="2" step="0.1" value={camera.zoom} onChange={e=>setCamera(c=>({...c,zoom:Number(e.target.value)}))} style={{width:80}} /></label>
      {reduced && <span>Reduce Motion: หยุดการเคลื่อนไหวอัตโนมัติ</span>}
    </div>
    <svg ref={canvas} viewBox="0 0 1000 640" aria-label="Interactive 3D knowledge graph" role="group" style={{width:'100%',display:'block',minHeight:280,maxHeight:'62vh',touchAction:'none',userSelect:'none',cursor:dragging?'grabbing':'grab'}}
      onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={finishDrag} onPointerCancel={finishDrag} onLostPointerCapture={finishDrag}>
      <defs><radialGradient id="graph3d-halo"><stop stopColor="#173350" stopOpacity=".6"/><stop offset="1" stopColor="#060a10" stopOpacity="0"/></radialGradient></defs>
      <ellipse cx="500" cy="320" rx="380" ry="300" fill="url(#graph3d-halo)"/>
      {([{x:320,y:0,z:0},{x:0,y:320,z:0},{x:0,y:0,z:320}]).map((axis,i)=>{const a=project3d({x:0,y:0,z:0},camera),b=project3d(axis,camera);return <g key={i} opacity=".5"><line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={['#f87171','#4ade80','#60a5fa'][i]} strokeDasharray="4 6"/><text x={b.x} y={b.y} fill="white" fontSize="13">{['X','Y','Z'][i]}</text></g>;})}
      {graphData.edges.map((edge, index) => {
        const a = byId.get(edge.source), b = byId.get(edge.target);
        if (!a || !b) return null;
        const coordinates = {x1:a.x, y1:a.y, x2:b.x, y2:b.y};
        const showFlow = relationFlow && (picked ? a.id === picked.id || b.id === picked.id : index % flowInterval === 0);
        return <g key={edge.id}>
          <line {...coordinates} stroke="#54718e" opacity=".25"><title>{`${edge.source} → ${edge.label} → ${edge.target}`}</title></line>
          {showFlow && <line {...coordinates} className="graph-relation-flow" pathLength="100" stroke="#c4b5fd" strokeWidth="3" strokeLinecap="round" strokeDasharray="4 96" pointerEvents="none" style={{animationDelay:`-${(index % 7) * 0.4}s`, animationPlayState:motion && !reduced ? 'running' : 'paused'}}/>}
        </g>;
      })}
      {events.map(event=><g key={event.id} data-live-event={event.id}>
        {event.object_ids.map(id=>{const target=byId.get(id);if(!target)return null;return <g key={id}><line x1={event.x} y1={event.y} x2={target.x} y2={target.y} stroke="#22d3ee" opacity=".75"/><circle data-live-particle={`${event.id}-${id}`} cx={event.x+(target.x-event.x)*(reduced?0.5:phase)} cy={event.y+(target.y-event.y)*(reduced?0.5:phase)} r="4" fill="#fef08a"/></g>;})}
        <circle cx={event.x} cy={event.y} r="10" fill="#22d3ee"/><text x={event.x+14} y={event.y-8} fill="#a5f3fc" fontSize="12">{`${eventLabel(event)} #${event.id}`}</text>
      </g>)}
      {projected.map(node=><g key={node.id} role="button" tabIndex={0} aria-label={`Inspect ${node.label}`} data-node-id={node.id} transform={`translate(${node.x} ${node.y})`} onClick={e=>{if(e.detail===0)setSelected(node.id);}} onFocus={()=>setHighlight(node.id)} onBlur={()=>setHighlight(null)} onPointerEnter={()=>setHighlight(node.id)} onPointerLeave={()=>setHighlight(null)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();setSelected(node.id);}}} style={{cursor:dragging?'grabbing':'pointer'}} opacity={Math.max(.4,Math.min(1,node.scale))}>
        <circle r={node.id===selected?12:7*node.scale} fill={colors[node.type]||'#94a3b8'} stroke={selected===node.id?'white':'#0f172a'} strokeWidth="2"/>
        {(graphData.nodes.length <= 16 || visibleLabelIds.has(node.id) || node.id === selected || node.id === highlight) &&
          <text x="12" y="4" fill="#e2e8f0" stroke="#060a10" strokeWidth="3" paintOrder="stroke" fontSize="14">{node.label.length>34?node.label.slice(0,34)+'…':node.label}</text>}
        <title>{`${node.label}\n${node.summary}`}</title>
      </g>)}
    </svg>
    {picked && <div className="p-3 border-t border-hairline text-sm"><strong>{picked.label}</strong><p>{picked.summary}</p><button className="border rounded px-3 py-1 mt-2" onClick={()=>onNodeClick(picked.id)}>Open in Knowledge Base →</button></div>}
    <div className="px-3 pb-3 text-xs text-textDim">ขีดม่วงแสดงทิศทางความสัมพันธ์ · เหตุการณ์สดเป็นจุดฟ้า มีจุดเหลืองวิ่งไปยังรายการที่เกี่ยวข้อง</div>
  </div>;
}
