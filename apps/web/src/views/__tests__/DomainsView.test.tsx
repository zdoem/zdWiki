import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { DomainsView } from '@/views/DomainsView';
import { countDomains, matchesDomain } from '@/lib/domains';

const fixtures = [
  { id: 'analysis-ledger', title: 'Ledger only', domains: ['Domain Expert', 'accounting'], tags: [] },
  { id: 'analysis-cash', title: 'Cash operations', domains: ['Domain Expert', 'finance', 'accounting'], tags: [] },
  { id: 'analysis-property', title: 'Property operations', domains: ['ExampleEstate', 'business-logic', 'Domain Expert', 'property_management'], tags: [] },
  { id: 'analysis-payments', title: 'Payments by tag', domains: [], tags: ['payments'] },
].map((item) => ({ ...item, type: 'analysis', summary: '', status: 'current', verification_status: 'source_backed' }));

vi.mock('@/store/consoleStore', () => ({ useConsole: () => ({
  knowledgeList: fixtures, domainFilter: 'finance', typeFilter: null,
  setDomainFilter: vi.fn(), setTypeFilter: vi.fn(), openDetail: vi.fn(),
  refreshData: vi.fn(), isLoading: false, theme: 'console',
}) }));
afterEach(cleanup);

describe('Domain Expert sub-area boundaries', () => {
  it('filters Finance in the real view without accounting-only or property siblings', () => {
    render(<DomainsView />);
    expect(screen.getByRole('heading', { name: 'Domain Objects (2)' })).toBeTruthy();
    expect(screen.getByText('Cash operations')).toBeTruthy();
    expect(screen.getByText('Payments by tag')).toBeTruthy();
    expect(screen.queryByText('Ledger only')).toBeNull();
    expect(screen.queryByText('Property operations')).toBeNull();
    expect(screen.getByRole('button', { name: 'Finance (2)' })).toBeTruthy();
  });
  it('unions parent membership without double counting multi-area records', () => {
    const counts = countDomains(fixtures);
    expect(counts.domain_expert).toBe(4);
    expect(counts.accounting).toBe(2);
    expect(counts.finance).toBe(2);
    expect(counts.property_management).toBe(1);
    expect(fixtures.filter((item) => matchesDomain(item, 'Domain Expert'))).toHaveLength(4);
  });
  it('accepts display names, stable area IDs and existing project domains', () => {
    expect(matchesDomain(fixtures[2], 'Property Management')).toBe(true);
    expect(matchesDomain(fixtures[2], 'property_management')).toBe(true);
    expect(matchesDomain(fixtures[2], 'ExampleEstate')).toBe(true);
    expect(matchesDomain(fixtures[2], 'business-logic')).toBe(true);
    expect(matchesDomain(fixtures[2], 'Finance')).toBe(false);
    expect(matchesDomain(fixtures[0], 'does-not-exist')).toBe(false);
  });
});
