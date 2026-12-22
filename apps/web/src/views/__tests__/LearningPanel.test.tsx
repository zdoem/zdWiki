import React from 'react';
import {describe,it,expect,vi,beforeEach,afterEach} from 'vitest';
import {render,screen,fireEvent,waitFor,cleanup} from '@testing-library/react';
import {LearningPanel,ProposalReview} from '../../components/LearningPanel';
import {learningOperation,fetchAllProposals,compileSource} from '@/lib/api';
import type {KnowledgeDetail,ProposalItem} from '@/lib/api';
vi.mock('@/lib/api',()=>({learningOperation:vi.fn(),fetchAllProposals:vi.fn(),fetchKnowledgeObject:vi.fn(),compileSource:vi.fn()}));
const detail:KnowledgeDetail={id:'loop-test',type:'engineering_loop',title:'Test',summary:'Goal',domains:[],tags:[],body:''};
beforeEach(()=>{vi.clearAllMocks();vi.mocked(fetchAllProposals).mockResolvedValue([]);vi.mocked(learningOperation).mockResolvedValue({});});
afterEach(cleanup);
describe('Learning workflow',()=>{
  it('offers recovery instead of reject for an interrupted approval',async()=>{
    const proposal={id:'prop-retry',candidate_title:'Lesson',action:'UPDATE',status:'applying',body:'Reviewed content'} as ProposalItem;
    const onChange=vi.fn();
    render(<ProposalReview proposal={proposal} onChange={onChange}/>);
    expect(screen.queryByText('Reject')).toBeNull();
    fireEvent.click(screen.getByText('Retry approval'));
    await waitFor(()=>expect(learningOperation).toHaveBeenCalledWith('prop-retry','approve',expect.objectContaining({actor_kind:'human'})));
    await waitFor(()=>expect(onChange).toHaveBeenCalledOnce());
  });
  it('allows skipping reflection without claiming understanding',async()=>{
    render(<LearningPanel detail={detail} onChange={()=>{}}/>);
    fireEvent.click(screen.getByText('Skip reflection'));
    await waitFor(()=>expect(learningOperation).toHaveBeenCalledWith('loop-test','reflections',expect.objectContaining({status:'skipped',actor_kind:'human'})));
    expect(screen.getByText(/submitting does not prove understanding/)).toBeTruthy();
  });
  it('keeps human drafts separate from agent suggestions',async()=>{
    render(<LearningPanel detail={{...detail,workflow:{reflections:[{id:'a',revision:1,status:'suggestion',cause:'AI idea',changed_mind:'',boundaries:'',next_time:'',actor:'bot',actor_kind:'agent',timestamp:'2026-11-27'}]}}} onChange={()=>{}}/>);
    fireEvent.change(screen.getByLabelText('What do you understand as the cause?'),{target:{value:'My explanation'}});
    fireEvent.click(screen.getByText('Save draft'));
    await waitFor(()=>expect(learningOperation).toHaveBeenCalledWith('loop-test','reflections',expect.objectContaining({cause:'My explanation',status:'draft'})));
    expect(screen.getByText('AI idea')).toBeTruthy();
  });
  it('shows backend gate errors without a saved message',async()=>{
    vi.mocked(learningOperation).mockRejectedValue(new Error('Verification evidence gate has not passed'));
    render(<LearningPanel detail={detail} onChange={()=>{}}/>);
    fireEvent.click(screen.getByText('Stage'));fireEvent.click(screen.getByText('Save'));
    await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('gate'));
    expect(screen.queryByText('Saved to Markdown.')).toBeNull();
  });
  it('does not verify criteria without explicit confirmation',async()=>{
    render(<LearningPanel detail={detail} onChange={()=>{}}/>);
    fireEvent.click(screen.getByText('Verification'));fireEvent.click(screen.getByText('Save'));
    await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('Confirm'));
    expect(learningOperation).not.toHaveBeenCalled();
  });
  it('defaults to deterministic compilation; semantic is explicit',async()=>{
    vi.mocked(compileSource).mockResolvedValue([]);
    render(<LearningPanel detail={{...detail,id:'source-test',type:'source'}} onChange={()=>{}}/>);
    fireEvent.click(screen.getByText('Compile proposals'));
    await waitFor(()=>expect(compileSource).toHaveBeenCalledWith('source-test','deterministic'));
    fireEvent.change(screen.getByLabelText('Compile mode'),{target:{value:'semantic'}});
    fireEvent.click(screen.getByText('Compile proposals'));
    await waitFor(()=>expect(compileSource).toHaveBeenCalledWith('source-test','semantic'));
  });
  it('requires an explicit conflict resolution at review',async()=>{
    const proposal={id:'prop-1',candidate_title:'Cache',action:'REQUIRE_REVIEW',status:'pending',body:'Both claims',citations:[{ref:'source@rev',quote:'Original quote'}]} as ProposalItem;
    render(<ProposalReview proposal={proposal} onChange={()=>{}}/>);
    fireEvent.change(screen.getByLabelText('Conflict resolution'),{target:{value:'separate'}});
    fireEvent.change(screen.getByLabelText('Applicability'),{target:{value:'Java 21 only'}});
    fireEvent.click(screen.getByText('Approve'));
    await waitFor(()=>expect(learningOperation).toHaveBeenCalledWith('prop-1','approve',expect.objectContaining({resolution:'separate',context:'Java 21 only'})));
    expect(screen.getByText('Original quote')).toBeTruthy();
  });
});
