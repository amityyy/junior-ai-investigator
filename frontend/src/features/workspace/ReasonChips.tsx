/** One click adds a suggested reason to the text box; a second pick is appended. */
export function ReasonChips({
  options,
  value,
  onPick,
}: {
  options: readonly string[]
  value: string
  onPick: (next: string) => void
}) {
  const current = value.trim()
  return (
    <div className="reason-chips" role="group" aria-label="Suggested reasons">
      {options.map((option) => (
        <button
          key={option}
          type="button"
          className="chip"
          disabled={current.includes(option)}
          onClick={() => onPick(current ? `${current} ${option}` : option)}
        >
          {option}
        </button>
      ))}
    </div>
  )
}
