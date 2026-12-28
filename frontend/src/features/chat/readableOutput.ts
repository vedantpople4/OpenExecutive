// A string (perhaps cut off at the end of the text) with the colon that makes it a field name,
// the start of a list, or a bare value such as a number.
const TOKEN = /"((?:[^"\\]|\\.)*)(?:"(\s*:)?|\\?$)|\[|[^\s"[\]{},:]+/g

const ESCAPES: Record<string, string> = { n: ' ', r: '', t: ' ' }

/**
 * The model answers in JSON. This makes a half-written answer readable, which JSON.parse
 * cannot do: field names become labels, and list items get a line each.
 */
export function readableOutput(json: string): string {
  let text = ''
  let afterLabel = false
  for (const [bare, string, colon] of json.replace(/```(?:json)?/g, '').matchAll(TOKEN)) {
    if (bare === '[') {
      afterLabel = false
      continue
    }
    const value = string?.replace(/\\(.)/g, (_, c: string) => ESCAPES[c] ?? c) ?? bare
    if (colon) {
      text += `\n${value.replace(/_/g, ' ')}:`
    } else {
      text += afterLabel ? ` ${value}` : `\n• ${value}`
    }
    afterLabel = Boolean(colon)
  }
  return text.trim()
}
