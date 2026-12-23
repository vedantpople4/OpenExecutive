import './QuestionHeading.css'

/**
 * The question is the page's title, not a message from one participant. Renders from local
 * optimistic state the instant PromptInput submits, before the request resolves.
 */
export function QuestionHeading({ prompt }: { prompt: string }) {
  return <h1 className="question-heading">{prompt}</h1>
}
