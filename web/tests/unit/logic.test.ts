import { readFileSync } from 'node:fs'
import { colorSchemeScript, format } from 'strata-react'
import { describe, expect, it } from 'vite-plus/test'
import { isDay, isMonth, monthName, shiftMonth, timeRange, today } from '../../src/dates'
import { initialEntries, systemNearlyFull, systemStatus, theatre } from '../../src/mocks/fixtures'
import { byDay, describeMonth } from '../../src/screens/CalendarScreen'
import { explain } from '../../src/screens/EntryScreen'
import { describeDisk, homeDisk, ofSize } from '../../src/screens/SystemScreen'

describe('dates', () => {
  it('moves by months across years and knows a real day', () => {
    expect(shiftMonth('2026-01', -1)).toBe('2025-12')
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect([isMonth('2026-13'), isDay('2026-02-30'), isDay('2026-02-28'), isDay('soon')]).toEqual([false, false, true, false])
    expect(today(new Date(2026, 0, 5, 23, 30))).toBe('2026-01-05')
    expect([timeRange(null, null), timeRange('09:00', null), timeRange('09:00', '10:00')]).toEqual(['All day', '09:00', '09:00 to 10:00'])
    expect(monthName('2026-11')).toBe('November 2026')
  })
})

describe('the calendar', () => {
  it('puts an entry on each of its days, marked by how sure it is, and says the month in a sentence', () => {
    const days = byDay(initialEntries)
    expect(days.get('2026-11-15')).toEqual([{ id: '3', text: 'Weekend on the coast', tone: 'dashed', state: 'possible' }])
    expect(describeMonth(initialEntries)).toBe(`${format.count(4, 'entry', 'entries')}: 1 confirmed, 2 possible, 1 still to come.`)
    expect(describeMonth([])).toBe('Nothing recorded this month.')
  })

  it('explains each status', () => {
    expect(explain({ ...theatre, status: 'possible', proposed: true })).toMatch(/not yet looked at/)
    expect(explain(theatre)).toMatch(/agrees with another source/)
    expect(explain({ ...theatre, confirmed_by_hand: true })).toBe('You said it happened.')
    expect(explain({ ...theatre, status: 'future' })).toBe('It has not started yet.')
    expect(explain({ ...theatre, status: 'possible' })).toMatch(/may not have gone/)
  })
})

describe('the System finding', () => {
  it("reads the home folder's disk and names the threshold crossed", () => {
    expect(homeDisk(systemStatus)).toEqual({ size: 512e9, used: 512e9 - 210.4e9, free: 210.4e9 })
    expect(
      homeDisk({
        ...systemStatus,
        folders: [{ name: 'home', path: '/x', exists: false, free_bytes: null, total_bytes: null }],
      }),
    ).toBeUndefined()
    expect(ofSize(301.6e9, 512e9)).toBe(`${format.bytes(301.6e9, 'GB')} of ${format.bytes(512e9, 'GB')}`)
    expect(describeDisk(systemStatus)).toBe(`Everything is running. The data disk is 59% full, with ${format.bytes(210.4e9)} free.`)
    expect(describeDisk(systemNearlyFull)).toMatch(/^The data disk is 96% full, .* Free space before entries stop saving\.$/)
    const filling = {
      ...systemStatus,
      folders: [{ name: 'home', path: '/x', exists: true, total_bytes: 100, free_bytes: 15 }],
    }
    expect(describeDisk(systemStatus, false)).toBe(
      `The server is not answering. When last read, the data disk was 59% full, with ${format.bytes(210.4e9)} free.`,
    )
    expect(describeDisk(filling)).toBe(`The data disk is 85% full, with ${format.bytes(15)} free. Nothing needs doing yet.`)
    const unread = { ...systemStatus, folders: [] }
    expect(describeDisk(unread)).toBe('Everything is running. The data disk could not be read.')
    expect(describeDisk(unread, false)).toBe('The server is not answering.')
  })
})

describe('index.html', () => {
  it('inlines the colour-scheme script ThemeProvider expects, so a dark page does not flash light', () => {
    const html = readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
    expect(html).toContain(`<script>${colorSchemeScript()}</script>`)
  })
})
