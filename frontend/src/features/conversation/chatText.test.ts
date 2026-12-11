import { describe, expect, it } from 'vitest'

import { readable } from './chatText'

const labels = new Map([
  ['E:C1006:duplicate_service_billed', 'Duplicate service billed: yes'],
  ['E:C1006:service_overlap_other_provider', 'Service overlap with another provider: yes'],
])

describe('readable', () => {
  it('turns an ID used as a word into its label', () => {
    expect(
      readable(
        'The strongest issue is the pattern: `E:C1006:duplicate_service_billed` and `E:C1006:service_overlap_other_provider`. Those can happen.',
        labels,
      ),
    ).toBe(
      'The strongest issue is the pattern: Duplicate service billed: yes and Service overlap with another provider: yes. Those can happen.',
    )
  })

  it('drops a bracketed list of IDs without leaving stray punctuation', () => {
    expect(
      readable(
        'A 57% above-peer amount (`E:C1006:weekly_visit_frequency`, `E:C1006:weekend_billing_ratio`, `E:C1006:amount_vs_peer_avg_pct`), but those can fit. Weak alone (E:C1006:shared_contact_with_provider, E:C1006:recent_policy_change_flag).',
      ),
    ).toBe('A 57% above-peer amount, but those can fit. Weak alone.')
  })

  it('keeps the full stop after an ID at the end of a sentence', () => {
    expect(readable('See the page D:C1006:doc-1:p1.', new Map([['D:C1006:doc-1:p1', 'Payment history, page 1']]))).toBe(
      'See the page Payment history, page 1.',
    )
  })
})
