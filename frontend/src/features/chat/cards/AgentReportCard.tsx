import { RoleBadge } from '../../../components/RoleBadge'
import { AlignmentScoreMeter } from '../../../components/AlignmentScoreMeter'
import { CollapsibleSection } from '../../../components/CollapsibleSection'
import { realScore } from '../../../lib/realScore'
import type { AgentReportEntry } from '../chat.types'
import { toTextList } from '../boardDecision'
import './AgentReportCard.css'

interface AgentReportCardProps {
  entry: AgentReportEntry
  /** One below the section it sits in: 3 in a phase, 4 in a round. */
  headingLevel?: 3 | 4
}

/** `items` can be missing: the backend leaves empty lists out of a report. */
function ListSection({ label, items: rawItems, level }: { label: string; items: unknown; level: 4 | 5 }) {
  const Heading = `h${level}` as const
  const items = toTextList(rawItems)
  if (items.length === 0) return null
  return (
    <div className="agent-report-card__list-section">
      <Heading>{label}</Heading>
      <ul>
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </div>
  )
}

/**
 * Renders one AgentReport. Reused for Phase-2 blind reports, Phase-2.5 specialist/team
 * reports, and Phase-3 round reports — it knows nothing about phases, rounds, or streaming
 * transport. Round-only fields render via the optional RoundDeltaSection below.
 */
export function AgentReportCard({ entry, headingLevel = 3 }: AgentReportCardProps) {
  const { agentName, report, parentCXO } = entry
  const isRoundReport = report.round_number > 0
  const Title = `h${headingLevel}` as const
  const level = headingLevel === 3 ? 4 : 5

  return (
    <article className="agent-report-card">
      <div className="agent-report-card__speaker">
        <RoleBadge name={agentName} />
        {parentCXO && <span className="agent-report-card__parent">Reports to {parentCXO.toUpperCase()}</span>}
        {report.is_fallback ? (
          <span className="agent-report-card__fallback-badge">Placeholder: the model did not answer</span>
        ) : (
          <AlignmentScoreMeter score={realScore(report)} />
        )}
      </div>
      <div className="agent-report-card__content">
        <Title className="agent-report-card__title">{report.title}</Title>

        <p className="agent-report-card__summary">{report.summary}</p>

        <CollapsibleSection
          title={
            <>
              Details<span className="sr-only"> of {report.title}</span>
            </>
          }
        >
          <ListSection level={level} label="Key findings" items={report.key_findings} />
          <ListSection level={level} label="Recommendations" items={report.recommendations} />
          <ListSection level={level} label="Risks" items={report.risks} />
          <ListSection level={level} label="Contingencies" items={report.contingencies} />
        </CollapsibleSection>

        {isRoundReport && <RoundDeltaSection report={report} level={level} />}
      </div>
    </article>
  )
}

function RoundDeltaSection({ report, level }: { report: AgentReportEntry['report']; level: 4 | 5 }) {
  const hasDelta = [
    report.agreements,
    report.conflicts,
    report.required_changes,
    report.revised_recommendations,
  ].some((items) => toTextList(items).length > 0)

  if (!hasDelta) return null

  return (
    <div className="agent-report-card__delta">
      <ListSection level={level} label="Agreements" items={report.agreements} />
      <ListSection level={level} label="Conflicts" items={report.conflicts} />
      <ListSection level={level} label="Required changes" items={report.required_changes} />
      <ListSection level={level} label="Revised recommendations" items={report.revised_recommendations} />
    </div>
  )
}
