"use client";
import React,{useEffect,useState,useCallback} from "react";
import {KnowledgeDetail,ProposalItem,learningOperation,fetchAllProposals,fetchKnowledgeObject,compileSource} from "@/lib/api";
const input="w-full rounded border border-hairline bg-surface p-2 text-sm text-textMain";
const button="rounded border border-hairline px-3 py-2 text-sm disabled:opacity-40";
const questions:Record<string,string>={cause:"What do you understand as the cause?",changed_mind:"What evidence changed your mind?",boundaries:"When does this apply, and when does it not?",next_time:"What will you do differently next time?"};
export function ProposalReview({proposal:p,onChange}:{proposal:ProposalItem;onChange:()=>void}){
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[resolution,setResolution]=useState("disputed"),[context,setContext]=useState("");
  async function act(action:string){setBusy(true);setError("");try{await learningOperation(p.id,action,{actor:"local-user",actor_kind:"human",resolution,context});onChange();}catch(e){setError(String(e));}finally{setBusy(false);}}
  return <section className="rounded border border-hairline p-3 space-y-2 text-textMain"><h4>{p.candidate_title} · {p.status}</h4><p className="text-sm">{p.reason}</p><p className="text-xs">Verification: {p.candidate_verification_status||"unverified"}. Approval does not verify evidence.</p>
    <details><summary>Candidate content and evidence</summary><pre className="whitespace-pre-wrap text-sm">{p.body}</pre>{p.citations?.map((c,i)=><blockquote key={i} className="break-words border-l-2 p-2">{c.quote}<footer>{c.ref}</footer></blockquote>)}{p.candidate_data?.provenance?.map((v,i)=><p key={i}>{v.actor_kind}: {v.actor} · {v.operation} · {v.model}</p>)}{p.candidate_data?.verifications?.map((v,i)=><p key={i}>{v.method}: {v.evidence}</p>)}</details>
    {p.action==="REQUIRE_REVIEW"&&<><label>Conflict resolution<select className={input} value={resolution} onChange={e=>setResolution(e.target.value)}><option value="disputed">Preserve both claims as disputed</option><option value="separate">Keep separate applicability</option></select></label>{resolution==="separate"&&<label>Applicability<textarea className={input} value={context} onChange={e=>setContext(e.target.value)}/></label>}</>}
    {error&&<p role="alert">{error}</p>}{p.status==="pending"&&<div className="flex gap-2"><button className={button} disabled={busy} onClick={()=>act("approve")}>Approve</button><button className={button} disabled={busy} onClick={()=>act("reject")}>Reject</button></div>}
    {p.status==="applying"&&<div className="space-y-2"><p className="text-sm">Approval was interrupted. Retry to finish saving and indexing.</p><button className={button} disabled={busy} onClick={()=>act("approve")}>Retry approval</button></div>}
  </section>;
}
export function LearningPanel({detail:d,onChange}:{detail:KnowledgeDetail;onChange:()=>void}){
  const [tab,setTab]=useState("reflections"),[values,setValues]=useState<Record<string,string>>({}),[dirty,setDirty]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(""),[message,setMessage]=useState("");
  const [proposals,setProposals]=useState<ProposalItem[]>([]);
  const [compileMode,setCompileMode]=useState<"deterministic"|"semantic">("deterministic");
  const loop=d.type==="engineering_loop";
  const load=useCallback(()=>fetchAllProposals().then(p=>setProposals(p.filter(x=>x.source_id===d.id))).catch(e=>setError(String(e))),[d.id]);
  useEffect(()=>{if(loop||d.type==="source")void load();},[d.type,loop,load]);
  useEffect(()=>{const fn=(e:BeforeUnloadEvent)=>{if(dirty){e.preventDefault();e.returnValue="";}};window.addEventListener("beforeunload",fn);return()=>window.removeEventListener("beforeunload",fn);},[dirty]);
  function change(k:string,v:string){setValues(prev=>({...prev,[k]:v}));setDirty(true);}
  function field(k:string,label:string,multi=false){return <label key={k} className="block text-sm">{label}{multi?<textarea className={input} rows={3} value={values[k]||""} onChange={e=>change(k,e.target.value)}/>:<input className={input} value={values[k]||""} onChange={e=>change(k,e.target.value)}/>}</label>;}
  function select(k:string,label:string,options:string[],fallback:string){return <label>{label}<select className={input} value={values[k]||fallback} onChange={e=>change(k,e.target.value)}>{options.map(o=><option key={o}>{o}</option>)}</select></label>;}
  async function submit(status?:string){setBusy(true);setError("");setMessage("");try{
    let data:Record<string,unknown>={...values,actor:values.actor||"local-user",actor_kind:"human"};
    if(tab==="reflections")data.status=status||"draft";
    if(tab==="test-results")data.result=values.result||"passed";
    if(tab==="verification"){
      const criteria=(values.acceptance_criteria||"").split("\n").map(x=>x.trim()).filter(Boolean);
      data={...data,method:values.method||"automated_test",work_kind:values.method==="review"?"analysis":"code",acceptance_criteria:criteria,outcomes:criteria.map(criterion=>({criterion,result:"passed"})),references:(values.references||"").split("\n").filter(Boolean)};
      if(values.confirm!=="yes")throw Error("Confirm you checked every criterion before verifying.");
    }
    if(tab==="reuse"){
      const target=await fetchKnowledgeObject(values.knowledge_id||"");
      const eventId=values.event_id||crypto.randomUUID();change("event_id",eventId);
      data={...data,event_id:eventId,knowledge_revision:target.revision,result:values.result||"inconclusive"};
    }
    if(tab==="stage")data={...data,stage:values.stage||"learn",status:"completed"};
    await learningOperation(d.id,tab,data);setDirty(false);setMessage("Saved to Markdown.");onChange();await load();
  }catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}}
  return <section className="space-y-4 rounded border border-hairline p-4 text-textMain"><h3 className="font-semibold">Evidence & learning</h3>
    <p className="text-sm">{d.verification_current?"Current structured verification available.":"No current structured verification. Legacy labels require review."}</p>
    <details><summary>Authorship and verification history</summary>{!d.provenance?.length&&<p>Authorship: unknown</p>}{d.provenance?.map((p,i)=><p key={i}>{p.timestamp} · {p.actor_kind}: {p.actor} · {p.operation}</p>)}{d.verifications?.map((v,i)=><div key={i} className="border-t border-hairline text-sm py-2"><p>{v.method} · {v.actor} · {v.timestamp}</p><p>{v.evidence}</p><p>Criteria: {v.criteria?.join("; ")}</p><p>Limits: {v.limitations||"See evidence"}</p></div>)}</details>
    {d.used_in?.map((e,i)=><p key={i}>Used in {e.loop_id}: {e.result} — {e.evidence}</p>)}
    {d.type==="source"&&<div className="space-y-3"><label>Compile mode<select className={input} value={compileMode} onChange={e=>setCompileMode(e.target.value as "deterministic"|"semantic")}><option value="deterministic">Extract sections (no LLM)</option><option value="semantic">Semantic synthesis (one LLM call)</option></select></label><button className={button} disabled={busy} onClick={async()=>{setBusy(true);setError("");try{await compileSource(d.id,compileMode);await load();}catch(e){setError(String(e));}finally{setBusy(false);}}}>{busy?"Compiling…":"Compile proposals"}</button>{error&&<p role="alert">{error}</p>}{proposals.map(p=><ProposalReview key={p.id} proposal={p} onChange={()=>{void load();onChange();}}/>)}</div>}
    {loop&&<><nav className="flex flex-wrap gap-2">{[["reflections","Reflection"],["test-results","Test result"],["verification","Verification"],["lesson-proposals","Propose lesson"],["reuse","Record reuse"],["stage","Stage"]].map(([id,label])=><button key={id} className={button} aria-pressed={tab===id} onClick={()=>{if(!dirty||window.confirm("Discard unsaved changes?")){setTab(id);setValues({});setDirty(false);setError("");setMessage("");}}}>{label}</button>)}</nav>
    {field("actor","Recorded by")}
    {tab==="reflections"&&<><p className="text-xs">Optional. Write in your own words; submitting does not prove understanding.</p>{Object.entries(questions).map(([k,v])=>field(k,v,true))}</>}
    {tab==="test-results"&&<>{field("command","Test command")}{field("evidence","Observed result / log",true)}{select("result","Result",["passed","failed"],"passed")}</>}
    {tab==="verification"&&<>{select("method","Verification method",["automated_test","review"],"automated_test")}{field("acceptance_criteria","Acceptance criteria (one per line)",true)}{field("evidence","Evidence for these criteria",true)}{values.method==="review"&&<>{field("review_method","Review method")}{field("references","References (one per line)",true)}{field("limitations","Limitations",true)}</>}<label className="flex gap-2"><input type="checkbox" checked={values.confirm==="yes"} onChange={e=>change("confirm",e.target.checked?"yes":"no")}/>I checked every listed criterion and each passed.</label></>}
    {tab==="lesson-proposals"&&<>{field("title","Lesson title")}{field("summary","Lesson and applicability",true)}</>}
    {tab==="reuse"&&<>{field("knowledge_id","Knowledge ID used in this loop")}{field("event_id","Event ID (generated if empty)")}{select("result","Outcome",["inconclusive","success","failure"],"inconclusive")}{field("evidence","Observed outcome and evidence",true)}</>}
    {tab==="stage"&&select("stage","Stage",["plan","implement","test","diagnose","fix","retest","verify","learn","stop"],"learn")}
    <div className="flex flex-wrap gap-2"><button className={button} disabled={busy} onClick={()=>submit()}>{busy?"Saving…":tab==="reflections"?"Save draft":"Save"}</button>{tab==="reflections"&&<><button className={button} disabled={busy} onClick={()=>submit("submitted")}>Submit reflection</button><button className={button} disabled={busy} onClick={()=>submit("skipped")}>Skip reflection</button></>}</div>
    {dirty&&<p className="text-xs">Unsaved changes</p>}{error&&<p role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
    <details><summary>Reflection history (including AI suggestions)</summary>{d.workflow?.reflections?.map(r=><article key={r.id} className="border-t border-hairline py-2 text-sm"><p>{r.status} · {r.actor_kind}: {r.actor} · revision {r.revision}</p><p>{r.cause}</p><p>{r.changed_mind}</p><p>{r.boundaries}</p><p>{r.next_time}</p></article>)}</details>
    <details><summary>Tests and reuse records</summary>{d.workflow?.tests?.map((t,i)=><p key={i}>{t.command}: {t.result} — {t.evidence}</p>)}{d.workflow?.reuse?.map(r=><p key={r.event_id}>{r.knowledge_id}: {r.result} — {r.evidence}</p>)}</details>
    {proposals.map(p=><ProposalReview key={p.id} proposal={p} onChange={()=>{void load();onChange();}}/>)}</>}
  </section>;
}
