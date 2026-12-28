// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen } from '@testing-library/react'
import { useState, type ComponentProps } from 'react'
import { buildMockTimeline } from '../../api/mock/timeline'
import { useRunStore } from '../../stores/useRunStore'
import { renderWithProviders } from '../../test/renderWithProviders'
import { ChatPanel } from './ChatPanel'
import { projectEventsToCards } from './projectEventsToCards'

const props = (overrides: Partial<ComponentProps<typeof ChatPanel>> = {}): ComponentProps<typeof ChatPanel> => ({
  prompt: null,
  cards: [],
  isStreaming: false,
  isSubmitting: false,
  isPastDecision: false,
  tab: 'transcript',
  onSubmit: vi.fn(),
  onStop: vi.fn(),
  onNewDecision: vi.fn(),
  onContinueDecision: vi.fn(),
  onCancelContinue: vi.fn(),
  ...overrides,
})

const question = () => screen.getByRole('textbox')

beforeEach(() => {
  useRunStore.setState({ selectedAgents: ['ceo', 'cfo', 'cto', 'cmo'], teamModeEnabled: false, activeRun: null })
})

describe('asking', () => {
  it('puts an example in the box to edit, without starting a run', () => {
    const p = props()
    renderWithProviders(<ChatPanel {...p} />)
    fireEvent.click(screen.getByRole('button', { name: /raise prices/ }))
    expect(question()).toHaveValue('Should we raise prices on the Pro tier by 15% next quarter?')
    expect(question()).toHaveFocus()
    expect(p.onSubmit).not.toHaveBeenCalled()
  })

  it('names each seat after the executive and describes it by their question', async () => {
    renderWithProviders(<ChatPanel {...props()} />)
    await screen.findByText('How much?')
    const seat = screen.getByRole('checkbox', { name: /^CFO\s*Chief Financial Officer$/ })
    expect(seat).toHaveAccessibleDescription('How much?')

    fireEvent.click(seat)
    expect(useRunStore.getState().selectedAgents).toEqual(['ceo', 'cto', 'cmo'])
  })

  it('says why it cannot send with nobody at the table', () => {
    useRunStore.setState({ selectedAgents: [] })
    renderWithProviders(<ChatPanel {...props()} />)
    expect(screen.getByRole('button', { name: 'Ask the board' })).toBeDisabled()
    expect(question()).toHaveAccessibleDescription('Choose at least one executive to take part.')
  })

  it('returns to the box rather than sending an empty question', () => {
    const p = props()
    renderWithProviders(<ChatPanel {...p} />)
    fireEvent.click(screen.getByRole('button', { name: 'Ask the board' }))
    expect(question()).toHaveFocus()
    expect(p.onSubmit).not.toHaveBeenCalled()
  })

  it('does not send while Enter is confirming a word in an input method', () => {
    const p = props()
    renderWithProviders(<ChatPanel {...p} />)
    fireEvent.change(question(), { target: { value: '値上げ' } })
    fireEvent.keyDown(question(), { key: 'Enter', isComposing: true })
    expect(p.onSubmit).not.toHaveBeenCalled()
    fireEvent.keyDown(question(), { key: 'Enter' })
    expect(p.onSubmit).toHaveBeenCalledWith('値上げ')
  })
})

describe('reading', () => {
  const timeline = buildMockTimeline('r1', 'Hire?', ['ceo', 'cfo', 'cto', 'cmo'])
  const until = (type: string) => timeline.slice(0, timeline.findIndex((e) => e.type === type) + 1)

  it('keeps focus in the box when a question is sent', () => {
    function Harness() {
      const [prompt, setPrompt] = useState<string | null>(null)
      return <ChatPanel {...props({ prompt, isStreaming: prompt !== null, onSubmit: setPrompt })} />
    }
    renderWithProviders(<Harness />)
    const before = question()
    before.focus()
    fireEvent.change(before, { target: { value: 'Hire?' } })
    fireEvent.keyDown(before, { key: 'Enter' })
    expect(screen.getByRole('heading', { level: 1, name: 'Hire?' })).toBeInTheDocument()
    expect(question()).toBe(before)
    expect(before).toHaveFocus()
  })

  it('reports progress in words while the board works', () => {
    const events = until('agent_speaking')
    useRunStore.setState({
      activeRun: { runId: 'r1', status: 'streaming', events, abortController: new AbortController() },
    })
    const cards = projectEventsToCards(events)
    renderWithProviders(<ChatPanel {...props({ prompt: 'Hire?', cards, isStreaming: true })} />)
    expect(screen.getByRole('progressbar', { name: 'Deliberation progress' })).toHaveAttribute(
      'aria-valuetext',
      'First positions, 0 of 4 reports, CEO is thinking',
    )
  })

  it('marks and announces the decision when it arrives', () => {
    const activeRun = { runId: 'r1', status: 'streaming' as const, events: timeline, abortController: new AbortController() }
    useRunStore.setState({ activeRun })
    function Harness() {
      const [done, setDone] = useState(false)
      return (
        <>
          <button onClick={() => setDone(true)}>finish</button>
          <ChatPanel
            {...props({
              prompt: 'Hire?',
              cards: projectEventsToCards(done ? timeline : until('synthesis_started')),
              isStreaming: !done,
            })}
          />
        </>
      )
    }
    renderWithProviders(<Harness />)
    expect(screen.getByText('Writing the decision')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'finish' }))
    expect(screen.getByText('Decision reached')).toBeInTheDocument()
    expect(screen.getByText('The board reached a decision.')).toBeInTheDocument()
  })

  it('turns into a contents list when the run is over', () => {
    renderWithProviders(<ChatPanel {...props({ prompt: 'Hire?', cards: projectEventsToCards(timeline) })} />)
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Discussion' }))
    expect(document.activeElement).toHaveAttribute('id', 'stage-deliberation')
  })

  it('puts the decision before the discussion that led to it', () => {
    renderWithProviders(<ChatPanel {...props({ prompt: 'Hire?', cards: projectEventsToCards(timeline) })} />)
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(headings).toEqual(['Board decision', 'First positions', 'Discussion'])
  })

  it('does not leave anyone thinking after a run is stopped', () => {
    renderWithProviders(
      <ChatPanel {...props({ prompt: 'Hire?', cards: projectEventsToCards(until('agent_speaking')) })} />,
    )
    expect(screen.queryByText(/is thinking/)).not.toBeInTheDocument()
  })

  it('offers a new question instead of a dead box on a past decision', () => {
    const p = props({ prompt: 'Hire?', isPastDecision: true })
    renderWithProviders(<ChatPanel {...p} />)
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Ask a new question' }))
    expect(p.onNewDecision).toHaveBeenCalledOnce()
  })
})
